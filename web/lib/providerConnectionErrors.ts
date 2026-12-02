export const providerConnectionErrors = {
  authentication_required: "Your app sign-in could not be verified. Sign in to the app, then reconnect OpenRouter.",
  callback_incomplete: "OpenRouter returned an incomplete connection address. Start a fresh connection from AI providers.",
  connection_expired: "This connection request expired or was replaced. Start a fresh OpenRouter connection.",
  provider_verification_failed: "OpenRouter could not verify the session credential. Start a fresh connection.",
  budget_verification_failed: "The new key's budget metadata could not be verified. Reconnect with a capped, non-resetting limit.",
  budget_policy_rejected: "The authorized key does not meet the credit-budget requirements. Reconnect with a fresh capped, non-resetting key.",
  models_unavailable: "No usable text models could be loaded for this OpenRouter connection.",
  service_unavailable: "The local connection service is unavailable. Try connecting again.",
  connection_rejected: "OpenRouter was not connected. Start a fresh connection from AI providers.",
} as const;

export function providerConnectionReason(reason: unknown): keyof typeof providerConnectionErrors {
  return typeof reason === "string" && Object.hasOwn(providerConnectionErrors, reason)
    ? reason as keyof typeof providerConnectionErrors : "connection_rejected";
}

export function providerConnectionError(reason: unknown) {
  return providerConnectionErrors[providerConnectionReason(reason)];
}
