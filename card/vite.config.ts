import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Three static pages: / (HYUDO studio landing), /maker/ (business card), /hanjum/ (product page).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { rollupOptions: { input: { main: "index.html", maker: "maker/index.html", hanjum: "hanjum/index.html" } } },
});
