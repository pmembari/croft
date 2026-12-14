//! Native Chromium-style icon controls for the Croft terminal workbench.
//! No Chromium/Electron process is needed for routine workbench chrome.
//! Graphical image overlays remain available through Croft's Kitty pipeline.
use ratatui::{
    buffer::Buffer,
    layout::Rect,
    style::{Color, Modifier, Style},
};
use unicode_width::UnicodeWidthStr;
use crate::theme::Theme;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActionTone { Primary, Secondary, Quiet, Danger }

fn colors(theme: Theme, tone: ActionTone, hovered: bool, disabled: bool) -> (Color, Color, Color) {
    if disabled {
        let gray = theme.ui(Color::Rgb(0x84, 0x8c, 0x96));
        return (theme.ui(Color::Rgb(0x27, 0x30, 0x39)), gray, gray);
    }
    let accent = theme.accent();
    match tone {
        ActionTone::Primary => (
            if hovered { theme.button() } else { theme.ui(Color::Rgb(0x1a, 0x70, 0x6a)) },
            Color::White, Color::White,
        ),
        ActionTone::Secondary => (
            theme.ui(if hovered { Color::Rgb(0x35, 0x4c, 0x5c) }
                     else { Color::Rgb(0x24, 0x35, 0x42) }),
            theme.ui(Color::Rgb(0xe4, 0xea, 0xf0)), accent,
        ),
        ActionTone::Quiet => (
            theme.ui(if hovered { Color::Rgb(0x32, 0x42, 0x52) }
                     else { Color::Rgb(0x22, 0x2d, 0x38) }),
            theme.ui(Color::Rgb(0xc9, 0xd4, 0xdf)), accent,
        ),
        ActionTone::Danger => (
            theme.ui(if hovered { Color::Rgb(0x80, 0x35, 0x43) }
                     else { Color::Rgb(0x5a, 0x2d, 0x3a) }),
            Color::White, Color::White,
        ),
    }
}

/// One-cell-high rounded button with a dedicated icon slot. Caller handles
/// mouse and keyboard interaction using the returned, unchanged hit rectangle.
pub fn action(
    buf: &mut Buffer, area: Rect, icon: char, label: &str,
    theme: Theme, tone: ActionTone, hovered: bool, disabled: bool,
) -> Rect {
    if area.width == 0 || area.height == 0 { return Rect::default(); }
    let (background, foreground, icon_color) = colors(theme, tone, hovered, disabled);
    let label_style = Style::default().fg(foreground).bg(background)
        .add_modifier(if matches!(tone, ActionTone::Primary) && !disabled {
            Modifier::BOLD
        } else { Modifier::empty() });
    let y = area.y;
    let right = area.right().saturating_sub(1);
    for x in area.x..area.right() {
        buf[(x, y)].set_symbol(" ").set_style(Style::default().bg(background));
    }
    if area.width >= 4 {
        buf[(area.x, y)].set_symbol("\u{e0b6}")
            .set_style(Style::default().fg(background).bg(Color::Reset));
        buf[(right, y)].set_symbol("\u{e0b4}")
            .set_style(Style::default().fg(background).bg(Color::Reset));
    }
    let left = area.x + u16::from(area.width > 2);
    let content_right = right.saturating_sub(u16::from(area.width > 2));
    if left < content_right {
        buf[(left, y)].set_char(icon)
            .set_style(Style::default().fg(icon_color).bg(background));
        let label_x = left.saturating_add(2);
        if label_x < content_right {
            buf.set_stringn(label_x, y, label,
                            usize::from(content_right - label_x), label_style);
        }
    }
    Rect { height: 1, ..area }
}

/// A consistent 3x3 image/icon tile with a colored language glyph fallback.
pub fn icon_tile(
    buf: &mut Buffer, area: Rect, glyph: char, glyph_color: Color,
    theme: Theme, hovered: bool,
) -> Rect {
    if area.width == 0 || area.height == 0 { return Rect::default(); }
    let rect = Rect { width: area.width.min(3), height: area.height.min(3), ..area };
    let fill = theme.ui(if hovered { Color::Rgb(0x38, 0x4a, 0x56) }
                        else { Color::Rgb(0x29, 0x36, 0x44) });
    buf.set_style(rect, Style::default().bg(fill));
    for y in rect.y..rect.bottom() {
        for x in rect.x..rect.right() { buf[(x, y)].set_char(' '); }
    }
    let center_x = rect.x + rect.width.saturating_sub(1) / 2;
    let center_y = rect.y + rect.height.saturating_sub(1) / 2;
    buf[(center_x, center_y)].set_char(glyph)
        .set_style(Style::default().fg(glyph_color).bg(fill));
    rect
}
pub fn action_width(label: &str) -> u16 {
    (UnicodeWidthStr::width(label) as u16).saturating_add(6).max(8)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn empty_area_has_no_hit_target() {
        let mut b = Buffer::empty(Rect::new(0,0,20,6));
        assert_eq!(action(&mut b, Rect::new(2,2,0,1), '\u{ea83}', "Open",
                          Theme::LOCH, ActionTone::Primary, false, false), Rect::default());
    }
    #[test]
    fn action_keeps_icon_label_and_hit_target() {
        let mut b = Buffer::empty(Rect::new(0,0,40,6));
        let area = Rect::new(2,2,24,1);
        assert_eq!(action(&mut b, area, '\u{ea83}', "Open SSH Config",
                          Theme::LOCH, ActionTone::Secondary, false, false), area);
        assert_eq!(b[(3,2)].symbol(), "\u{ea83}");
        assert_eq!(b[(5,2)].symbol(), "O");
    }
    #[test]
    fn icon_tile_geometry_is_stable() {
        let mut b = Buffer::empty(Rect::new(0,0,20,8));
        assert_eq!(icon_tile(&mut b, Rect::new(2,1,3,3), '\u{e73c}',
                             Color::Blue, Theme::LOCH, false), Rect::new(2,1,3,3));
        assert_eq!(b[(3,2)].symbol(), "\u{e73c}");
    }
    #[test]
    fn label_width_is_cell_aware() {
        assert_eq!(action_width("Open"), 10);
    }
}
