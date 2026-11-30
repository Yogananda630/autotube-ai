import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, uploadReferenceImage } from "@/lib/api";

const responseImage = {
  filename: "asset-id_image.png", name: "image.png", size: 10,
  url: "/projects/project-1/images/asset-id_image.png", scene_id: "scene-1",
};

beforeEach(() => vi.stubGlobal("fetch", vi.fn()));
afterEach(() => vi.unstubAllGlobals());

describe("reference image API client", () => {
  it("sends an optional scene_id through the same-origin authenticated proxy", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValue(new Response(JSON.stringify(responseImage), { status: 201, headers: { "Content-Type": "application/json" } }));
    const file = new File(["pixels"], "my image.png", { type: "image/png" });

    await expect(uploadReferenceImage("project-1", file, "scene-1")).resolves.toEqual(responseImage);
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/backend/projects/project-1/images?filename=my+image.png&scene_id=scene-1");
    expect(options?.headers).toEqual({ "Content-Type": "image/png" });
    expect(options?.body).toBe(file);
    expect(options?.cache).toBe("no-store");
    expect(options?.headers).not.toHaveProperty("Authorization");
  });

  it("omits scene_id for project-level uploads", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValue(new Response(JSON.stringify(responseImage), { status: 201, headers: { "Content-Type": "application/json" } }));
    await uploadReferenceImage("project-1", new File(["pixels"], "image.png", { type: "image/png" }));
    expect(fetchMock.mock.calls[0][0]).toBe("/api/backend/projects/project-1/images?filename=image.png");
  });

  it.each([
    [401, "session expired"],
    [403, "permission"],
    [404, "no longer available"],
    [500, "server error"],
  ])("maps HTTP %s to a safe, useful asset error", async (status, expected) => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ detail: { message: "C:\\private\\storage\\secret.png" } }), {
      status, headers: { "Content-Type": "application/json" },
    }));
    const error = await uploadReferenceImage("project-1", new File(["pixels"], "image.png", { type: "image/png" })).catch(err => err);
    expect(error).toBeInstanceOf(ApiError);
    expect(error.message.toLowerCase()).toContain(expected);
    expect(error.message).not.toContain("private");
  });

  it("turns a network failure into an actionable backend-unavailable message", async () => {
    vi.mocked(fetch).mockRejectedValue(new TypeError("network details"));
    await expect(uploadReferenceImage("project-1", new File(["pixels"], "image.png", { type: "image/png" })))
      .rejects.toMatchObject({ status: 0, message: expect.stringContaining("API is unavailable") });
  });
});
