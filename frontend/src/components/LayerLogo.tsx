import React from "react";

export function LayerLogo({ size = 32 }: { size?: number }) {
  return (
    <div
      className="flex items-center justify-center shrink-0"
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 32 32"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        {/* Crisp offset geometric sheets */}
        <rect
          x="10"
          y="4"
          width="17"
          height="17"
          rx="4"
          fill="#E2E8F0"
        />
        <rect
          x="7.5"
          y="7.5"
          width="17"
          height="17"
          rx="4"
          fill="#94A3B8"
        />
        <rect
          x="5"
          y="11"
          width="17"
          height="17"
          rx="4"
          fill="#0F172A"
        />
        <path
          d="M11 16.5V22.5H16.5"
          stroke="#FFFFFF"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </div>
  );
}
