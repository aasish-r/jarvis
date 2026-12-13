package com.jarvis.wellbeing.ui.theme

import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/**
 * Tokens Material3 does not model directly, carried through a CompositionLocal.
 * Colors and the single reserved floating shadow come from `index.css`.
 */
data class JarvisTokens(
    val bgPage: Color = BgPage,
    val bgRail: Color = BgRail,
    val bgCard: Color = BgCard,
    val bgChip: Color = BgChip,
    val bgEdit: Color = BgEdit,
    val bgHover: Color = BgHover,
    val borderDefault: Color = BorderDefault,
    val borderSubtle: Color = BorderSubtle,
    val borderFocus: Color = BorderFocus,
    val borderMenu: Color = BorderMenu,
    val textPrimary: Color = TextPrimary,
    val textSecondary: Color = TextSecondary,
    val textMuted: Color = TextMuted,
    val textDim: Color = TextDim,
    val textDisabled: Color = TextDisabled,
    val nonText: Color = NonTextGrey,
    /** The accent (umber). Kept as `gold` for the call sites; text-safe. */
    val gold: Color = AccentGold,
    val umber: Color = AccentUmber,
    /** Gold as a fill only, never text. */
    val goldFill: Color = AccentGoldFill,
    val goldSoft: Color = AccentGoldSoft,
    val goldPale: Color = AccentGoldPale,
    val red: Color = AccentRed,
    val lifeWorkBg: Color = LifeWorkBg,
    val lifeWorkBorder: Color = LifeWorkBorder,
    val lifeWorkText: Color = LifeWorkText,
    val lifePersonalBg: Color = LifePersonalBg,
    val lifePersonalBorder: Color = LifePersonalBorder,
    val lifePersonalText: Color = LifePersonalText,
    /** `shadow.floating`: 0 6px 20px rgba(45,42,38,0.08) — bell dropdown only. */
    val floatingShadowElevation: Dp = 6.dp,
)

val LocalJarvisTokens = staticCompositionLocalOf { JarvisTokens() }
