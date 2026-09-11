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
  'src/components/AssistantConversation.tsx',
  'src/components/AttachmentThumb.tsx',
  'src/components/CommentBubble.tsx',
  'src/components/CommentComposer.tsx',
  'src/components/CommentThread.tsx',
  'src/components/DayWorkoutsList.tsx',
  'src/components/DeficitChart.tsx',
  'src/components/DietChart.tsx',
  'src/components/DigitalWellbeingRailCard.tsx',
  'src/components/DowChipPicker.tsx',
  'src/components/FeedbackModal.tsx',
  'src/components/FitnessStatRow.tsx',
  'src/components/GCalReauthBanner.tsx',
  'src/components/GoalLinkPicker.tsx',
  'src/components/GoogleCalendarPanel.tsx',
  'src/components/GuidelinesProgress.tsx',
  'src/components/HealthAccessPanel.tsx',
  'src/components/HealthCycleRail.tsx',
  'src/components/HealthIssueCard.tsx',
  'src/components/HealthIssuesTab.tsx',
  'src/components/HealthMergeDialog.tsx',
  'src/components/HealthOccurrenceEditor.tsx',
  'src/components/HealthQuickLog.tsx',
  'src/components/MealDatePicker.tsx',
  'src/components/MentalFocusDashboard.tsx',
  'src/components/NextDayPlanningReviewModal.tsx',
  'src/components/ProgressSidePanel.tsx',
  'src/components/ProgressTransformationCalendar.tsx',
  'src/components/QuickAddModal.tsx',
  'src/components/SessionFeedbackForm.tsx',
  'src/components/SuggestionReviewModal.tsx',
  'src/components/TelegramLink.tsx',
  'src/components/VisitBriefBuilder.tsx',
  'src/components/VisitBriefPrint.tsx',
  'src/components/WeeklyReflectionBellItem.tsx',
  'src/components/WeightChart.tsx',
  'src/components/WellbeingPanel.tsx',
  'src/components/WorkoutHeatmap.tsx',
  'src/pages/HealthAccess.tsx',
  'src/pages/HealthVisitBrief.tsx',
  'src/pages/Progress.tsx',
  'src/pages/SessionResolutionPage.tsx',
  'src/pages/WholeHealth.tsx',
  'src/viewComponents/ConfirmationCard.tsx',
  'src/viewComponents/DayPlanView.tsx',
  'src/viewComponents/GoalListView.tsx',
  'src/viewComponents/GuidelineListView.tsx',
  'src/viewComponents/MoodView.tsx',
  'src/viewComponents/NutritionLogView.tsx',
  'src/viewComponents/SleepView.tsx',
  'src/viewComponents/TaskBoardView.tsx',
  'src/viewComponents/TaskListView.tsx',
  'src/viewComponents/TaskSummaryList.tsx',
  'src/viewComponents/TaskTodayView.tsx',
  'src/viewComponents/WeightTrendView.tsx',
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
