// Carrier contact rules for ops edits. The verified contact is where verification codes go (spec §10),
// so it's validated here and only ever logged masked.

const EMAIL = /^[^\s@]{1,64}@[^\s@]+\.[^\s@]{2,}$/;
const E164 = /^\+[1-9]\d{6,14}$/;

export const isEmail = (value: string) => value.length <= 254 && EMAIL.test(value);
export const isE164 = (value: string) => E164.test(value);

/** "dispatch@carrier.example" -> "d***@carrier.example" */
export function maskEmail(email: string): string {
  const at = email.indexOf("@");
  return at > 0 ? `${email[0]}***${email.slice(at)}` : "***";
}

/** "+13125550123" -> "***0123" */
export function maskPhone(phone: string): string {
  return phone.length > 4 ? `***${phone.slice(-4)}` : "***";
}
