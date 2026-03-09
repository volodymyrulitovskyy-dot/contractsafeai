"use client";

type GoogleAuthButtonProps = {
  onClick: () => void | Promise<void>;
  disabled?: boolean;
  label?: string;
};

function GoogleIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" focusable="false">
      <path
        fill="#EA4335"
        d="M9 7.363V10.8h4.773C13.563 11.905 12.48 14.036 9 14.036c-2.883 0-5.236-2.39-5.236-5.336S6.117 3.364 9 3.364c1.64 0 2.742.709 3.37 1.31l2.3-2.339C13.264 1.01 11.415 0 9 0 4.03 0 0 4.03 0 9s4.03 9 9 9 8.636-3.765 8.636-9c0-.604-.066-1.19-.182-1.757H9z"
      />
      <path
        fill="#34A853"
        d="M1.037 5.055l2.823 2.07A5.39 5.39 0 019 3.364c1.64 0 2.742.709 3.37 1.31l2.3-2.339C13.264 1.01 11.415 0 9 0 5.54 0 2.537 1.98 1.037 5.055z"
      />
      <path
        fill="#FBBC05"
        d="M9 18c2.354 0 4.337-.777 5.783-2.114l-2.67-2.214c-.738.503-1.685.8-3.113.8-3.467 0-4.558-2.125-4.773-3.224L1.427 13.4A8.994 8.994 0 009 18z"
      />
      <path
        fill="#4285F4"
        d="M17.636 9c0-.604-.066-1.19-.182-1.757H9V10.68h4.773c-.2 1.105-1.293 3.236-4.773 3.236-2.883 0-5.236-2.39-5.236-5.336 0-.64.112-1.252.313-1.82L1.254 4.69A8.996 8.996 0 000 9c0 4.97 4.03 9 9 9s8.636-3.765 8.636-9z"
      />
    </svg>
  );
}

export default function GoogleAuthButton({
  onClick,
  disabled = false,
  label = "Continue with Google",
}: GoogleAuthButtonProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="w-full flex items-center justify-center gap-2 py-2.5 px-4 border border-gray-300 rounded-lg shadow-sm text-sm font-medium text-gray-800 bg-white hover:bg-gray-50 disabled:opacity-50"
    >
      <GoogleIcon />
      <span>{label}</span>
    </button>
  );
}
