import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: { extend: { colors: { ink: "#17211f", paper: "#f7f8f6", line: "#e7eae6", accent: "#1f6b58" } } },
  plugins: [],
};
export default config;
