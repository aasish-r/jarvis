import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import tseslint from 'typescript-eslint'
import { defineConfig, globalIgnores } from 'eslint/config'
import designSystem from './eslint-rules/design-system.js'

// Files that predate the design system. Each migration phase removes its own
// files from this list. The list ends empty and this override is deleted in
// phase 7. See docs/product/plans/2026-09-11-design-system-migration.md.
const pendingMigration = [
  'src/components/FeedbackModal.tsx',
  'src/components/GoalLinkPicker.tsx',
  'src/components/NextDayPlanningReviewModal.tsx',
  'src/components/QuickAddModal.tsx',
  'src/components/SuggestionReviewModal.tsx',
]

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
  {
    files: pendingMigration,
    rules: {
      'design-system/no-off-system-utilities': 'off',
    },
  },
])
