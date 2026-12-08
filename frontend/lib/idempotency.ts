export type IdempotencyAttempt = {
  key: string;
  identity: string;
};

export function requestIdentity(productDescription: string, buyerCategories: string[]): string {
  return JSON.stringify({
    productDescription: productDescription.trim(),
    buyerCategories: [...buyerCategories].sort(),
  });
}

export function sameRequestAttempt(
  current: IdempotencyAttempt | null,
  identity: string,
): IdempotencyAttempt {
  if (current?.identity === identity) return current;
  return { key: crypto.randomUUID(), identity };
}
