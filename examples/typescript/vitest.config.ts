import { defineConfig } from "vitest/config";

// Files run one at a time: a fresh test account may run only a few sandboxes at once.
export default defineConfig({ test: { testTimeout: 120_000, fileParallelism: false } });
