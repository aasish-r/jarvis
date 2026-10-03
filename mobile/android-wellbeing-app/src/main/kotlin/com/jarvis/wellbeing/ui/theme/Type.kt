package com.jarvis.wellbeing.ui.theme

import androidx.compose.material3.Typography
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import com.jarvis.wellbeing.R

/** Fraunces — for anything emotionally weighted (headings, narration). */
val Fraunces = FontFamily(
    Font(R.font.fraunces_regular, FontWeight.Normal),
    Font(R.font.fraunces_medium, FontWeight.Medium),
    Font(R.font.fraunces_semibold, FontWeight.SemiBold),
)

/** Inter — for anything operational (labels, buttons, metadata). */
val Inter = FontFamily(
    Font(R.font.inter_regular, FontWeight.Normal),
    Font(R.font.inter_medium, FontWeight.Medium),
    Font(R.font.inter_semibold, FontWeight.SemiBold),
)

/**
 * Type scale mirroring `frontend/src/index.css` (`--text-*`) and
 * `docs/design-system.md` §2.2. Sizes are px == sp at the design baseline.
 */
val JarvisTypography = Typography(
    // display 32 / 1.15 / 400 / -0.02em
    displayLarge = TextStyle(
        fontFamily = Fraunces,
        fontWeight = FontWeight.Normal,
        fontSize = 32.sp,
        lineHeight = 36.8.sp,
        letterSpacing = (-0.64).sp,
    ),
    // hero 22 / 1.2 / 400 / -0.015em
    headlineLarge = TextStyle(
        fontFamily = Fraunces,
        fontWeight = FontWeight.Normal,
        fontSize = 22.sp,
        lineHeight = 26.4.sp,
        letterSpacing = (-0.33).sp,
    ),
    // page sub 24 / 1.2 / 400 / -0.015em
    headlineMedium = TextStyle(
        fontFamily = Fraunces,
        fontWeight = FontWeight.Normal,
        fontSize = 24.sp,
        lineHeight = 28.8.sp,
        letterSpacing = (-0.36).sp,
    ),
    // body.serif 15 / 1.7 / 400
    headlineSmall = TextStyle(
        fontFamily = Fraunces,
        fontWeight = FontWeight.Normal,
        fontSize = 15.sp,
        lineHeight = 25.5.sp,
    ),
    // heading.rail 14 / 1.3 / 500 / -0.01em
    titleMedium = TextStyle(
        fontFamily = Inter,
        fontWeight = FontWeight.Medium,
        fontSize = 14.sp,
        lineHeight = 18.2.sp,
        letterSpacing = (-0.14).sp,
    ),
    // body.serif 15 / 1.7 / 400
    bodyLarge = TextStyle(
        fontFamily = Fraunces,
        fontWeight = FontWeight.Normal,
        fontSize = 15.sp,
        lineHeight = 25.5.sp,
    ),
    // body.sans 13 / 1.5 / 400
    bodyMedium = TextStyle(
        fontFamily = Inter,
        fontWeight = FontWeight.Normal,
        fontSize = 13.sp,
        lineHeight = 19.5.sp,
    ),
    // label.small 11 / 1.5 / 400
    bodySmall = TextStyle(
        fontFamily = Inter,
        fontWeight = FontWeight.Normal,
        fontSize = 11.sp,
        lineHeight = 16.5.sp,
    ),
    // button 12 / 500
    labelLarge = TextStyle(
        fontFamily = Inter,
        fontWeight = FontWeight.Medium,
        fontSize = 12.sp,
        lineHeight = 18.sp,
    ),
    // tiny 10 / 1.4 / 500
    labelMedium = TextStyle(
        fontFamily = Inter,
        fontWeight = FontWeight.Medium,
        fontSize = 10.sp,
        lineHeight = 14.sp,
    ),
    // micro 9 / 1.3 / 500 / 0.1em
    labelSmall = TextStyle(
        fontFamily = Inter,
        fontWeight = FontWeight.Medium,
        fontSize = 9.sp,
        lineHeight = 11.7.sp,
        letterSpacing = 0.9.sp,
    ),
)
