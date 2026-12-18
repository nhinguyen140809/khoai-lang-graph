import { defineConfig } from '@hey-api/openapi-ts'

// Input is a snapshot of the schema of the backend, create_app().openapi(). No task writes it yet,
// so the client of src/shared/api is written by hand (root CONTRIBUTING: API Contract).
export default defineConfig({
  input: './openapi.json',
  output: 'src/shared/api/generated',
  plugins: [
    // A call throws on an error status, as apiRequest of src/shared/api does.
    { name: '@hey-api/client-fetch', throwOnError: true },
    // Answers are checked with zod at run time, as the hand-written schemas check them.
    'zod',
    { name: '@hey-api/sdk', validator: true },
  ],
})
