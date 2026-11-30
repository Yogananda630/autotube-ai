# Public deployment security integration

Before exposing the API publicly, terminate HTTPS at a trusted reverse proxy and apply IP-based rate limits to account creation and login. Do not trust `X-Forwarded-For` supplied directly by clients; configure the proxy to overwrite it from the actual connection address.

Example Nginx directives (adjust burst and sustained limits to the deployment):

```nginx
http {
    limit_req_zone $binary_remote_addr zone=auth_by_ip:10m rate=5r/m;

    server {
        location = /api/auth/register {
            limit_req zone=auth_by_ip burst=3 nodelay;
            proxy_pass http://autotube_backend;
        }
        location = /api/auth/login {
            limit_req zone=auth_by_ip burst=3 nodelay;
            proxy_pass http://autotube_backend;
        }
    }
}
```

Set `APP_ENV=production`, `AUTH_SECRET_KEY` to a random value of at least 32 characters, and `VIDEO_CLOUD_ENABLED=false`. Keep provider credentials out of source control and logs. The application does not implement an IP rate limiter itself; public ingress is required to enforce one.
