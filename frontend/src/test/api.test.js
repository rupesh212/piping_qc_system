import axios from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import api from "../services/api";

describe("api client 401 interceptor", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("attaches bearer token when present", () => {
    localStorage.setItem("token", "my-jwt");
    const handler = api.interceptors.request.handlers[0].fulfilled;
    const config = handler({ headers: {} });
    expect(config.headers.Authorization).toBe("Bearer my-jwt");
  });

  it("clears token without redirecting on /auth/login 401", async () => {
    localStorage.setItem("token", "stale-jwt");
    const rejected = api.interceptors.response.handlers[0].rejected;
    const err = { response: { status: 401 }, config: { url: "/auth/login" } };
    await expect(rejected(err)).rejects.toBe(err);
    expect(localStorage.getItem("token")).toBeNull();
  });

  it("refreshes access token on 401 and retries original request", async () => {
    localStorage.setItem("token", "expired-jwt");
    localStorage.setItem("refresh_token", "rt-old");

    const postSpy = vi.spyOn(axios, "post").mockResolvedValueOnce({
      data: { access_token: "new-jwt", refresh_token: "rt-new" },
    });
    const reqSpy = vi.spyOn(api, "request").mockResolvedValueOnce({
      data: { ok: true },
    });

    const rejected = api.interceptors.response.handlers[0].rejected;
    const res = await rejected({
      response: { status: 401 },
      config: { url: "/iso/", headers: {} },
    });

    expect(postSpy).toHaveBeenCalledWith("/api/v1/auth/refresh", {
      refresh_token: "rt-old",
    });
    expect(localStorage.getItem("token")).toBe("new-jwt");
    expect(localStorage.getItem("refresh_token")).toBe("rt-new");
    expect(reqSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        url: "/iso/",
        _retry: true,
        headers: expect.objectContaining({ Authorization: "Bearer new-jwt" }),
      })
    );
    expect(res).toEqual({ data: { ok: true } });
  });

  it("clears both tokens when refresh fails", async () => {
    localStorage.setItem("token", "expired-jwt");
    localStorage.setItem("refresh_token", "rt-revoked");

    vi.spyOn(axios, "post").mockRejectedValueOnce(new Error("401"));
    const rejected = api.interceptors.response.handlers[0].rejected;
    const err = { response: { status: 401 }, config: { url: "/iso/", headers: {} } };

    await expect(rejected(err)).rejects.toBe(err);
    expect(localStorage.getItem("token")).toBeNull();
    expect(localStorage.getItem("refresh_token")).toBeNull();
  });

  it("defaults baseURL to relative /api/v1", () => {
    expect(api.defaults.baseURL).toBe("/api/v1");
  });
});
