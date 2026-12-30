export function sessionExpired(status: unknown): boolean {
  return status === "idle_expired" || status === "absolute_expired";
}

export function requiresAuthorization(code?: string): boolean {
  return code === "answer_session_expired" || code === "answer_session_required";
}
