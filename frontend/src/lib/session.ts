import { queryClient } from "./queryClient";
import { apiPost } from "./api";
export function beginSession(): void { queryClient.clear(); }
export async function endSession(redirectTo = "/login"): Promise<void> {
  await apiPost("/auth/logout");
  localStorage.removeItem("token");
  queryClient.clear();
  window.location.assign(redirectTo);
}
