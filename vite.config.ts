import { readFileSync } from 'node:fs';
import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';

/** The first picture is wanted before any script has run: its file name depends on how many hours were rendered. */
const heroPreload = (): Plugin => ({
  name: 'hero-preload',
  transformIndexHtml(html) {
    const { hero } = JSON.parse(readFileSync('src/scenes.json', 'utf8'));
    const link = (shape: 'wide' | 'tall', media: string) =>
      `<link rel="preload" as="image" type="image/avif" fetchpriority="high" media="${media}" href="/scenes/hero/${shape}/${String(hero[shape].best).padStart(3, '0')}.avif" />`;
    return html.replace('<!--hero-preload-->', `${link('wide', '(min-aspect-ratio: 801/1000)')}\n    ${link('tall', '(max-aspect-ratio: 4/5)')}`);
  },
});

export default defineConfig({
  plugins: [react(), heroPreload()],
  build: { target: 'es2022', cssTarget: ['safari15', 'chrome107', 'firefox104'], chunkSizeWarningLimit: 1300 },
  server: { host: true, port: 5173 },
  preview: { host: true, port: 4173 },
});
