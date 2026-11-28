export const live = Boolean(process.env.SANDBOXPLEASE_BASE_URL && process.env.SANDBOXPLEASE_TEST_API_KEY);
if (live) process.env.SANDBOXPLEASE_API_KEY = process.env.SANDBOXPLEASE_TEST_API_KEY;
