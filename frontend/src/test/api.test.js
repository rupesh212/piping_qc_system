import { describe, expect, it, vi, beforeEach } from "vitest";
import api from "../services/api";

describe("api client 401 interceptor", () => {
  beforeEach(() => {
    localStorage.clear();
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

  it("defaults baseURL to relative /api/v1", () => {
    expect(api.defaults.baseURL).toBe("/api/v1");
  });
});
