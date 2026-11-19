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
  {
    // The interactive-element seam (P3-F1). Enforced only on the surfaces
    // migrated onto the src/ui primitives so far; enabling it app-wide would
    // flag the legacy tree. Add each file here as it migrates. See
    // src/ui/README.md and the rule's doc comment.
    files: [
      'src/components/AssistantConversation.tsx',
      'src/components/TaskDetailModal.tsx',
      'src/hooks/useTaskDetailModal.ts',
      // Settings redesign (#202): panels fully migrated onto src/ui primitives.
      'src/components/ProfileForm.tsx',
      'src/components/NotificationsPanel.tsx',
      'src/components/GoogleCalendarPanel.tsx',
      'src/components/WellbeingBrowserCard.tsx',
      'src/components/WellbeingDevicesCard.tsx',
      'src/components/WellbeingTrackedItemsCard.tsx',
      'src/components/WellbeingEraseCard.tsx',
      'src/components/WellbeingPairingCode.tsx',
      // The suggestion review Pane is built entirely from src/ui primitives.
      'src/viewComponents/SuggestionReviewView.tsx',
      // Note detail + its comment composer are built entirely from src/ui
      // primitives (ADR-0053 annotation surface).
      'src/components/NoteDetailModal.tsx',
      'src/components/CommentComposer.tsx',
      'src/components/CommentThread.tsx',
      // The Money revamp (#358) is built entirely from src/ui primitives.
      'src/pages/Money.tsx',
      'src/components/finance/CashFlowSummary.tsx',
      'src/components/finance/DirectionPicker.tsx',
      'src/components/finance/TransactionModal.tsx',
      'src/components/finance/AvailableLine.tsx',
      'src/components/finance/GmailStatusChip.tsx',
      'src/components/finance/MoneyFeed.tsx',
      'src/components/finance/MoneySettingsDrawer.tsx',
      'src/components/finance/TransactionDrawer.tsx',
      'src/components/finance/TransactionFields.tsx',
      'src/components/finance/WhereItWent.tsx',
      'src/components/finance/SpendingTrendsCard.tsx',
      'src/components/finance/TrendModeToggle.tsx',
      // Bills grow up (#519): the Bills card and the suggested Bills list.
      'src/components/finance/BillsCard.tsx',
      'src/components/finance/SuggestedBills.tsx',
    ],
    plugins: { 'design-system': designSystem },
    rules: {
      'design-system/no-raw-interactive': 'error',
    },
  },
])
