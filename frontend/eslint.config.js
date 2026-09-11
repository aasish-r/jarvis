import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import tseslint from 'typescript-eslint'
import { defineConfig, globalIgnores } from 'eslint/config'
import designSystem from './eslint-rules/design-system.js'

// The design-system rule is enforced across the whole frontend. New UI must be
// built from the primitives in src/ui (see src/ui/README.md); off-system
// colors, raw hex, arbitrary type sizes, and off-system radius/shadow fail lint.
export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    plugins: { 'design-system': designSystem },
    languageOptions: {
      globals: globals.browser,
    },
    rules: {
      'design-system/no-off-system-utilities': 'error',
    },
  },
])
