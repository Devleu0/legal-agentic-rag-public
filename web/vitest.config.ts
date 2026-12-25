import { defineConfig, mergeConfig } from 'vitest/config'
import viteConfig from './vite.config'

// The app's own config, plus what only the tests need: some read the backend's files
// (prompts.ANSWER_LAYOUT, trust.WEIGHTS) to catch the screen drifting from them, and
// Vite refuses files outside web/ unless allowed. The dev server is not affected.
export default mergeConfig(
  viteConfig,
  defineConfig({
    server: { fs: { allow: ['..'] } },
    test: { include: ['src/**/*.test.ts'] },
  }),
)
