import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatDate(date: string | null | undefined): string {
  if (!date) return "-";
  return new Date(date).toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatCurrency(
  amount: number | null | undefined,
  currency = "USD"
): string {
  if (amount == null) return "-";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
  }).format(amount);
}

export function statusColor(status: string): string {
  const colors: Record<string, string> = {
    active: "bg-green-100 text-green-800",
    draft: "bg-gray-100 text-gray-800",
    expired: "bg-red-100 text-red-800",
    terminated: "bg-red-100 text-red-800",
    pending_review: "bg-yellow-100 text-yellow-800",
    pending_approval: "bg-amber-100 text-amber-800",
    completed: "bg-green-100 text-green-800",
    queued: "bg-violet-100 text-violet-800",
    uploaded: "bg-blue-100 text-blue-800",
    processing: "bg-yellow-100 text-yellow-800",
    extracting_text: "bg-indigo-100 text-indigo-800",
    classifying: "bg-indigo-100 text-indigo-800",
    matching: "bg-indigo-100 text-indigo-800",
    indexing: "bg-indigo-100 text-indigo-800",
    extracting_fields: "bg-indigo-100 text-indigo-800",
    failed: "bg-red-100 text-red-800",
    approved: "bg-green-100 text-green-800",
    rejected: "bg-red-100 text-red-800",
  };
  return colors[status] || "bg-gray-100 text-gray-800";
}

const LEGACY_PLACEHOLDER_CUSTOMERS = new Set(["beta llc", "acme corp", "acme corporation"]);
const LEGACY_PLACEHOLDER_CONTRACT_NAMES = new Set(["master services agreement"]);
const LEGACY_PLACEHOLDER_PAYMENT_TERMS = new Set(["net 30", "net30", "net-30"]);
const LEGACY_PLACEHOLDER_TOTAL_VALUE = 100000;
const LEGACY_PLACEHOLDER_EFFECTIVE_DATE = "2023-12-31";
const LEGACY_PLACEHOLDER_EXPIRATION_DATE = "2025-12-30";
const INVALID_CUSTOMER_EXACT = new Set(["-", "--", "n/a", "na", "none", "null", "unknown", "page 1 of 1"]);
const INVALID_CUSTOMER_PHRASES = [
  "in such connection",
  "conditions or formation",
  "data recipient with",
  "one party may need",
  "to disclose",
  "confidential",
];
const INVALID_CUSTOMER_TOKENS = new Set(["cse"]);
const GENERIC_CUSTOMER_TOKENS = new Set([
  "vendor",
  "customer",
  "party",
  "parties",
  "recipient",
  "disclosing",
  "receiving",
  "purpose",
]);
const INVALID_CONTRACT_NAME_EXACT = new Set([
  "-",
  "--",
  "n/a",
  "na",
  "none",
  "null",
  "unknown",
  "contract",
  "agreement",
  "nda",
  "msa",
  "sow",
  "order form",
  "amendment",
  "page 1 of 1",
]);
const INVALID_CONTRACT_NAME_PHRASES = [
  "in such connection",
  "one party may need",
  "conditions or formation",
  "data recipient with",
  "to disclose to the other",
];
const CONTRACT_TITLE_HINTS = [
  "agreement",
  "contract",
  "amendment",
  "statement of work",
  "order form",
  "services",
  "nda",
  "msa",
  "sow",
  "purchase",
  "license",
];
const CONTRACT_NAME_STOPWORDS = new Set([
  "the",
  "and",
  "or",
  "in",
  "such",
  "connection",
  "one",
  "party",
  "may",
  "need",
  "to",
  "of",
  "with",
  "for",
  "this",
  "that",
]);
const LEGAL_ENTITY_SUFFIXES = new Set([
  "llc",
  "inc",
  "incorporated",
  "corp",
  "corporation",
  "ltd",
  "limited",
  "co",
  "company",
  "group",
  "holdings",
  "lp",
  "llp",
  "plc",
  "trust",
  "partners",
]);
const NON_ENTITY_STOPWORDS = new Set([
  "in",
  "such",
  "connection",
  "one",
  "party",
  "may",
  "need",
  "to",
  "the",
  "or",
  "this",
  "with",
  "of",
  "and",
  "for",
  "regarding",
  "agreement",
  "confidential",
  "recipient",
  "conditions",
  "formation",
  "program",
]);

function normalizePlaceholderText(value: string | null | undefined): string {
  return (value || "").trim().toLowerCase();
}

function isLikelyCustomerVendorName(value: string): boolean {
  const normalized = normalizePlaceholderText(value);
  if (!normalized) return false;
  if (INVALID_CUSTOMER_EXACT.has(normalized)) return false;
  if (normalized.startsWith("page ")) return false;
  if (INVALID_CUSTOMER_PHRASES.some((phrase) => normalized.includes(phrase))) return false;

  const tokens = normalized.match(/[a-z0-9&']+/g) || [];
  if (tokens.length === 0 || tokens.length > 8) return false;
  if (tokens.some((token) => token.length > 40)) return false;
  if (tokens.some((token) => INVALID_CUSTOMER_TOKENS.has(token))) return false;

  const hasLegalSuffix = tokens.some((token) => LEGAL_ENTITY_SUFFIXES.has(token));
  const hasGenericRoleToken = tokens.some((token) => GENERIC_CUSTOMER_TOKENS.has(token));
  if (hasGenericRoleToken && !hasLegalSuffix) return false;
  const stopwordCount = tokens.filter((token) => NON_ENTITY_STOPWORDS.has(token)).length;
  if (!hasLegalSuffix && stopwordCount >= 2) return false;
  if (!hasLegalSuffix && tokens.length >= 5) return false;
  return true;
}

function isLikelyContractName(value: string): boolean {
  const normalized = normalizePlaceholderText(value);
  if (!normalized) return false;
  if (isLegacyPlaceholderContractName(value)) return false;
  if (INVALID_CONTRACT_NAME_EXACT.has(normalized)) return false;
  if (normalized.startsWith("page ") || normalized.startsWith("section ") || normalized.startsWith("article ")) return false;
  if (/^page\s+\d+\s*(?:of\s+\d+)?$/i.test(normalized)) return false;
  if (INVALID_CONTRACT_NAME_PHRASES.some((phrase) => normalized.includes(phrase))) return false;
  if (
    normalized.startsWith("this ") ||
    normalized.startsWith("whereas ") ||
    normalized.startsWith("between ") ||
    normalized.startsWith("by and between ")
  ) {
    return false;
  }

  const tokens = normalized.match(/[a-z0-9&']+/g) || [];
  if (tokens.length < 2 || tokens.length > 18) return false;

  const hintPresent = CONTRACT_TITLE_HINTS.some((hint) => normalized.includes(hint));
  const stopwordCount = tokens.filter((token) => CONTRACT_NAME_STOPWORDS.has(token)).length;
  if (!hintPresent && tokens.length >= 7) return false;
  if (!hintPresent && stopwordCount / tokens.length >= 0.5) return false;

  return true;
}

export function isLegacyPlaceholderCustomer(value: string | null | undefined): boolean {
  return LEGACY_PLACEHOLDER_CUSTOMERS.has(normalizePlaceholderText(value));
}

export function isLegacyPlaceholderContractName(value: string | null | undefined): boolean {
  return LEGACY_PLACEHOLDER_CONTRACT_NAMES.has(normalizePlaceholderText(value));
}

export function isLegacyPlaceholderPaymentTerms(value: string | null | undefined): boolean {
  return LEGACY_PLACEHOLDER_PAYMENT_TERMS.has(normalizePlaceholderText(value));
}

export function isLegacyPlaceholderTotalValue(value: number | null | undefined): boolean {
  if (value == null) return false;
  return Math.abs(Number(value) - LEGACY_PLACEHOLDER_TOTAL_VALUE) < 0.01;
}

export function isLegacyPlaceholderDate(value: string | null | undefined): boolean {
  if (!value) return false;
  const normalized = String(value).slice(0, 10);
  return normalized === LEGACY_PLACEHOLDER_EFFECTIVE_DATE || normalized === LEGACY_PLACEHOLDER_EXPIRATION_DATE;
}

export function sanitizeDisplayCustomer(...candidates: Array<string | null | undefined>): string | null {
  for (const candidate of candidates) {
    if (!candidate) continue;
    const trimmed = candidate.trim();
    if (!trimmed) continue;
    if (isLegacyPlaceholderCustomer(trimmed)) continue;
    if (!isLikelyCustomerVendorName(trimmed)) continue;
    return trimmed;
  }
  return null;
}

export function sanitizeDisplayContractName(...candidates: Array<string | null | undefined>): string | null {
  for (const candidate of candidates) {
    if (!candidate) continue;
    const trimmed = candidate.trim();
    if (!trimmed) continue;
    if (isLegacyPlaceholderContractName(trimmed)) continue;
    if (!isLikelyContractName(trimmed)) continue;
    return trimmed;
  }
  return null;
}
