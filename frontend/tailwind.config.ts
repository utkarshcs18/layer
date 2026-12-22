import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        layer: {
          bg: "#111214",
          sidebar: "#16171A",
          card: "#1C1D21",
          border: "#27282D",
          muted: "#8E929B",
        },
      },
    },
  },
  plugins: [],
};

export default config;
