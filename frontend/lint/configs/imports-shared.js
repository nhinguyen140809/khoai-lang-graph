import { defineConfig } from 'eslint/config'

import {
  frameComponentPattern,
  frameHookPattern,
  framePurePaths,
  framePurePattern,
  frameStorePattern,
} from '../lib/imports/frame-patterns.constants.js'
import { restrictImports } from '../lib/imports/restrict-imports.utils.js'
import { sharedCodePatterns } from '../lib/imports/shared-patterns.constants.js'
import { viewAreaPattern } from '../lib/imports/area-patterns.constants.js'
import { wrappedLibraryImports } from '../lib/imports/wrapped-libraries.constants.js'

export default defineConfig([
  {
    // Shared code never depends on the layers above it.
    files: ['src/shared/**/*.{ts,tsx}'],
    rules: restrictImports({ paths: wrappedLibraryImports, patterns: sharedCodePatterns }),
  },
  {
    // Shared code imports itself one way: a cycle between two of its parts is never allowed, for
    // neither of them could stand alone, and the order of loading would decide what works. The
    // resolver reads the paths of the tsconfig so that the alias imports resolve too, and the
    // parser of TypeScript is named so that the walk can read the files it steps through.
    files: ['src/shared/**/*.{ts,tsx}'],
    settings: {
      'import/parsers': { '@typescript-eslint/parser': ['.ts', '.tsx'] },
      'import/resolver': { typescript: { alwaysTryTypes: true } },
    },
    rules: { 'import/no-cycle': 'error' },
  },
  {
    // The layers of the frame: components.
    files: ['src/shared/components/frame/**/*.tsx'],
    ignores: ['**/__tests__/**'],
    rules: restrictImports({
      paths: wrappedLibraryImports,
      patterns: [...sharedCodePatterns, frameComponentPattern],
    }),
  },
  {
    // The layers of the frame: hooks.
    files: ['src/shared/components/frame/**/hooks/*.ts'],
    rules: restrictImports({
      paths: wrappedLibraryImports,
      patterns: [...sharedCodePatterns, frameHookPattern],
    }),
  },
  {
    // The layers of the frame: stores.
    files: ['src/shared/components/frame/**/*.store.ts'],
    rules: restrictImports({
      paths: wrappedLibraryImports,
      patterns: [...sharedCodePatterns, frameStorePattern],
    }),
  },
  {
    // The layers of the frame: pure files.
    files: ['src/shared/components/frame/**/*.@(utils|constants|types).ts'],
    rules: restrictImports({
      paths: [...wrappedLibraryImports, ...framePurePaths],
      patterns: [...sharedCodePatterns, framePurePattern],
    }),
  },
  {
    // The wrappers in src/shared/components/ui import the libraries they wrap.
    files: ['src/shared/components/ui/**/*.{ts,tsx}'],
    rules: restrictImports({ patterns: sharedCodePatterns }),
  },
  {
    // The route helper writes the address of a page without the folder of the area that holds it.
    files: ['src/shared/routes/typed-route/**/*.ts'],
    rules: restrictImports({
      paths: wrappedLibraryImports,
      patterns: sharedCodePatterns.filter((pattern) => pattern !== viewAreaPattern),
    }),
  },
])
