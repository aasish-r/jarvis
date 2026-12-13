package com.jarvis.wellbeing.ui.theme

import androidx.compose.ui.graphics.Color

/**
 * Jarvis design tokens as Compose colors: look A, "Warm paper, sharper"
 * (revamp #570 G1, `mocks/A-KIT.md`). One accent, umber, carries links, ghost
 * buttons, timers and the focus ring; gold is a FILL only, never text; red is
 * for delete text only. No white cards on cream, no gradients, no dark theme.
 */
// Backgrounds
val BgPage = Color(0xFFF7F4EE)
val BgRail = Color(0xFFF1ECE2)
/** Cards sit on the rail colour: look A has no white cards on cream. */
val BgCard = Color(0xFFF1ECE2)
val BgChip = Color(0xFFECE3D2)
val BgButtonPrimary = Color(0xFF1F1C18)
val BgButtonPrimaryHover = Color(0xFF332E28)
val BgButtonPrimaryActive = Color(0xFF1F1C18)
/** The menu / sheet surface. */
val BgEdit = Color(0xFFFDFBF7)
val BgHover = Color(0xFFEFE9DD)

// Borders
val BorderDefault = Color(0xFFDDD5C6)
val BorderSubtle = Color(0xFFDDD5C6)
val BorderMenu = Color(0xFFCFC6B6)
val BorderFocus = Color(0xFF8A5A1F)

// Text
val TextPrimary = Color(0xFF1F1C18)
val TextSecondary = Color(0xFF4A443B)
val TextMuted = Color(0xFF62594D)
/** Text never goes lighter than muted (contrast); the old dim maps onto it. */
val TextDim = Color(0xFF62594D)
/** Non-text grey: dividers, drag handles, dashed circles. */
val NonTextGrey = Color(0xFF8C8270)
val TextDisabled = Color(0xFF8C8270)
val TextOncardDark = Color(0xFFF7F4EE)

// Accents
/** The one accent, umber: links, ghost buttons, timers, focus ring, chart line. */
val AccentUmber = Color(0xFF8A5A1F)
/**
 * Historical name for the accent. Every `gold` use in the app is text or a
 * line, so it resolves to umber; the gold FILL is [AccentGoldFill].
 */
val AccentGold = AccentUmber
/** Gold as a fill only (dots, sparkline area). Never text. */
val AccentGoldFill = Color(0xFFC89B63)
val AccentGoldSoft = Color(0xFFC89B63)
/** The chip / selected-pill fill. */
val AccentGoldPale = Color(0xFFECE3D2)
val AccentGoldDark = Color(0xFF6F4817)
/** Delete text only. */
val AccentRed = Color(0xFFA8452C)
val AccentRedDark = Color(0xFF8E3A25)
val DangerBg = Color(0xFFF6E9E3)
val Scrim = Color(0x731F1C18) // ink at 45%

// Life-area chips
val LifeWorkBg = Color(0xFFECE3D2)
val LifeWorkBorder = Color(0xFFECE3D2)
val LifeWorkText = Color(0xFF8A5A1F)
val LifePersonalBg = Color(0xFFEEF3EA)
val LifePersonalBorder = Color(0xFFD9E3D2)
val LifePersonalText = Color(0xFF4F6148)
