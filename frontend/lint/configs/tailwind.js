import path from 'node:path'

import { defineConfig } from 'eslint/config'
import betterTailwind from 'eslint-plugin-better-tailwindcss'

import { frontendRoot } from '../lib/paths.utils.js'
import { libraryClasses } from '../lib/tailwind/library-classes.constants.js'

export default defineConfig([
  {
    // A class that Tailwind does not know styles nothing and says nothing about it: a typo, or two
    // names glued into one. The rule reads the classes from the styles of the app, so a utility or
    // an animation added there is known at once.
    files: ['src/**/*.{ts,tsx}'],
    plugins: { 'better-tailwindcss': betterTailwind },
    settings: {
      'better-tailwindcss': { entryPoint: path.join(frontendRoot, 'src/app/styles.css') },
    },
    rules: {
      'better-tailwindcss/no-unknown-classes': ['error', { ignore: libraryClasses }],
    },
  },
])
