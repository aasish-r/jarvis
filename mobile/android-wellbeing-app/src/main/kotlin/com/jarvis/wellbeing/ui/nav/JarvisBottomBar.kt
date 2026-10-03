package com.jarvis.wellbeing.ui.nav

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens

/**
 * Mockup `.bottomnav` / `.navitem` (section 01): `bg.card`, 1px top
 * `border.subtle`, items in `text.dim`; the active icon sits in a 58x29
 * gold-pale pill and the label switches to `text.primary`.
 */
@Composable
fun JarvisBottomBar(
    selected: JarvisTab,
    onSelect: (JarvisTab) -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Column(
        modifier = modifier
            .fillMaxWidth()
            .background(tokens.bgCard)
            .navigationBarsPadding(),
    ) {
        HorizontalDivider(thickness = 1.dp, color = tokens.borderSubtle)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(start = 10.dp, end = 10.dp, top = 7.dp, bottom = 3.dp),
        ) {
            JarvisTab.entries.forEach { tab ->
                val active = tab == selected
                Column(
                    modifier = Modifier
                        .weight(1f)
                        .clip(JarvisPill)
                        .selectable(
                            selected = active,
                            role = Role.Tab,
                            onClick = { onSelect(tab) },
                        )
                        .padding(top = 3.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Box(
                        modifier = Modifier
                            .width(58.dp)
                            .height(29.dp)
                            .clip(JarvisPill)
                            .background(if (active) tokens.goldPale else Color.Transparent),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            painter = painterResource(tab.icon),
                            contentDescription = tab.label,
                            tint = if (active) tokens.textPrimary else tokens.textDim,
                            modifier = Modifier.size(19.dp),
                        )
                    }
                    Spacer(Modifier.height(3.dp))
                    Text(
                        text = tab.label,
                        style = MaterialTheme.typography.labelMedium,
                        color = if (active) tokens.textPrimary else tokens.textDim,
                    )
                }
            }
        }
    }
}
