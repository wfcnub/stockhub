import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': new URL('./src', import.meta.url).pathname },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./vitest.setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    restoreMocks: true,
    // Tests must not depend on the shell: CI and `npm run check` may set these for the build.
    env: {
      NEXT_PUBLIC_API_URL: '',
      NEXT_PUBLIC_ADMIN_ACTIONS: '',
      BACKEND_INTERNAL_URL: '',
      BACKEND_PROXY_TIMEOUT_MS: '',
    },
  },
});
