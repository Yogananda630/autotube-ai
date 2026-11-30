import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import StudioApp from "@/components/studio-app";
import { api, ApiError, uploadReferenceImage, type Project, type ReferenceImage, type Scene } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  API_BASE: "/api/backend", api: vi.fn(), uploadReferenceImage: vi.fn(),
  ApiError: class ApiError extends Error { status: number; constructor(message: string, status: number) { super(message); this.status = status; } },
}));
const mockedApi = vi.mocked(api);
const mockedUpload = vi.mocked(uploadReferenceImage);

const scene: Scene = {
  id: "scene-1", number: 1, description: "A traveler enters the garden.", visual_prompt: "A quiet garden at dawn.",
  camera_movement: "Slow pan", lighting: "Soft sunrise", duration_seconds: 5, narration: "The garden was quiet.", clip_available: false,
};
const project: Project = {
  id: "project-1", title: "The Garden", script: "A traveler enters a quiet garden at dawn.", language: "en",
  aspect_ratio: "16:9", options: {}, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
  scenes: [scene], jobs: [],
};
const storedImage: ReferenceImage = {
  filename: "asset-id_garden.png", name: "garden.png", size: 18,
  url: "/projects/project-1/images/asset-id_garden.png", scene_id: "scene-1",
};

let assets: ReferenceImage[] = [];
afterEach(() => cleanup());
beforeEach(() => {
  localStorage.setItem("autotube-language", "en");
  assets = [];
  mockedApi.mockReset();
  mockedUpload.mockReset();
  mockedApi.mockImplementation(async (path, init) => {
    if (path === "/projects" && !init?.method) return [project] as never;
    if (path === "/providers") return {} as never;
    if (path === "/projects/project-1/images" && !init?.method) return [...assets] as never;
    throw new Error(`Unexpected API request: ${String(path)} ${String(init?.method)}`);
  });
  mockedUpload.mockImplementation(async (_projectId, file, sceneId) => {
    const returned = { ...storedImage, name: file.name, scene_id: sceneId || null };
    assets = [...assets, returned];
    return returned;
  });
});

async function openProject(user = userEvent.setup()) {
  render(<StudioApp />);
  await user.click(await screen.findByText("The Garden"));
  return user;
}

function fileInput() {
  return screen.getByLabelText("Add reference images") as HTMLInputElement;
}

describe("studio reference image management", () => {
  it("uploads project-level images and renders the refreshed backend asset list", async () => {
    const user = await openProject();
    await user.upload(fileInput(), new File(["image"], "front.png", { type: "image/png" }));

    expect(await screen.findByText("Uploaded: front.png.")).toBeTruthy();
    expect(mockedUpload).toHaveBeenCalledWith("project-1", expect.any(File), undefined);
    const displayed = await screen.findByRole("img", { name: "front.png" });
    expect(displayed.getAttribute("src")).toContain("/api/backend/projects/project-1/images/asset-id_garden.png");
    expect(mockedApi.mock.calls.filter(([path]) => path === "/projects/project-1/images").length).toBeGreaterThanOrEqual(2);
  });

  it("associates an upload with the selected scene and labels the backend result", async () => {
    const user = await openProject();
    await user.selectOptions(screen.getByLabelText("Reference image scene association"), "scene-1");
    await user.upload(fileInput(), new File(["image"], "character.webp", { type: "image/webp" }));

    expect(mockedUpload).toHaveBeenCalledWith("project-1", expect.any(File), "scene-1");
    expect(await screen.findByText("Scene 1")).toBeTruthy();
    expect(screen.getByText(/video reference selection remains project-wide/)).toBeTruthy();
  });

  it("reports successful and failed files and refreshes assets after a partial batch failure", async () => {
    mockedUpload.mockImplementationOnce(async (_projectId, file) => {
      assets = [{ ...storedImage, name: "stored-good.png", scene_id: null }];
      return { ...storedImage, name: "upload-response-is-not-the-list.png" };
    }).mockRejectedValueOnce(new ApiError("The uploaded image is malformed.", 415));
    const user = await openProject();
    await user.upload(fileInput(), [
      new File(["good"], "good.png", { type: "image/png" }),
      new File(["bad"], "bad.png", { type: "image/png" }),
    ]);

    expect(await screen.findByText("Uploaded: good.png.")).toBeTruthy();
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", expect.stringContaining("bad.png"));
    expect(screen.getByRole("alert").textContent).toContain("The uploaded image is malformed.");
    expect(await screen.findByRole("img", { name: "stored-good.png" })).toBeTruthy();
    expect(screen.queryByRole("img", { name: "upload-response-is-not-the-list.png" })).toBeNull();
    expect(mockedApi.mock.calls.filter(([path]) => path === "/projects/project-1/images").length).toBeGreaterThanOrEqual(2);
  });

  it("keeps an image visible until delete succeeds, then refreshes the backend list", async () => {
    assets = [storedImage];
    let confirmDelete!: () => void;
    const deleteRequest = new Promise<void>(resolve => { confirmDelete = resolve; });
    mockedApi.mockImplementation(async (path, init) => {
      if (path === "/projects" && !init?.method) return [project] as never;
      if (path === "/providers") return {} as never;
      if (path === "/projects/project-1/images" && !init?.method) return [...assets] as never;
      if (path === `/projects/project-1/images/${storedImage.filename}` && init?.method === "DELETE") {
        await deleteRequest;
        assets = [];
        return undefined as never;
      }
      throw new Error(`Unexpected API request: ${String(path)} ${String(init?.method)}`);
    });
    const user = await openProject();
    const remove = await screen.findByRole("button", { name: "Remove garden.png" });
    await user.click(remove);
    expect(screen.getByRole("img", { name: "garden.png" })).toBeTruthy();
    expect((remove as HTMLButtonElement).disabled).toBe(true);
    confirmDelete();
    await waitFor(() => expect(screen.queryByRole("img", { name: "garden.png" })).toBeNull());
    expect(await screen.findByText("Deleted garden.png.")).toBeTruthy();
  });

  it("retains the image and explains an expired session when deletion is rejected", async () => {
    assets = [storedImage];
    const user = await openProject();
    mockedApi.mockImplementation(async (path, init) => {
      if (path === "/projects" && !init?.method) return [project] as never;
      if (path === "/providers") return {} as never;
      if (path === "/projects/project-1/images" && !init?.method) return [...assets] as never;
      if (path.endsWith(storedImage.filename) && init?.method === "DELETE") throw new ApiError("Your session expired or sign-in is required. Sign in again to continue.", 401);
      throw new Error("Unexpected request");
    });
    await user.click(await screen.findByRole("button", { name: "Remove garden.png" }));
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", expect.stringContaining("session expired"));
    expect(screen.getByRole("img", { name: "garden.png" })).toBeTruthy();
  });

  it("keeps the preview when the backend reports that an asset is missing", async () => {
    assets = [storedImage];
    const user = await openProject();
    mockedApi.mockImplementation(async (path, init) => {
      if (path === "/projects" && !init?.method) return [project] as never;
      if (path === "/providers") return {} as never;
      if (path === "/projects/project-1/images" && !init?.method) return [...assets] as never;
      if (path.endsWith(storedImage.filename) && init?.method === "DELETE") throw new ApiError("This project or resource is no longer available. Refresh and try again.", 404);
      throw new Error("Unexpected request");
    });
    await user.click(await screen.findByRole("button", { name: "Remove garden.png" }));
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", expect.stringContaining("no longer available"));
    expect(screen.getByRole("img", { name: "garden.png" })).toBeTruthy();
  });

  it("prevents duplicate submissions while an upload is pending", async () => {
    let finishUpload!: () => void;
    const pending = new Promise<void>(resolve => { finishUpload = resolve; });
    mockedUpload.mockImplementation(async (_projectId, file) => {
      await pending;
      assets = [{ ...storedImage, name: file.name }];
      return { ...storedImage, name: file.name };
    });
    const user = await openProject();
    await user.upload(fileInput(), new File(["image"], "once.png", { type: "image/png" }));
    expect(fileInput().disabled).toBe(true);
    expect(mockedUpload).toHaveBeenCalledTimes(1);
    finishUpload();
    await screen.findByText("Uploaded: once.png.");
  });
});
