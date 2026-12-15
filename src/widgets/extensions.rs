//! The Extensions side-panel: a VS Code-style list of bundled and installed
//! extensions grouped under BUILT-IN / INSTALLED headers, each row carrying a
//! coloured language/file mark, a toggle switch, and a one-line blurb. A filter
//! box at the top narrows the list as you type.
//!
//! The panel is a pure projection of [`crate::lsp::manifest::summaries`] plus
//! the per-id enabled state held in [`crate::prefs`]; the app feeds both in via
//! [`ExtensionsPanel::set_items`] whenever the view is shown or a toggle flips,
//! and pushes the active [`crate::theme::Theme`] each frame so the panel matches
//! the rest of the chrome on both the Black and Dark-Blue themes. The widget
//! never touches prefs itself — it only reports which row / switch / clear-button
//! the pointer hit, and the app does the enable/disable + persistence + gating.
//! The filter is local-only: there is no marketplace, so it narrows the
//! installed list rather than searching a remote registry.

use crate::widgets::surface::put_clipped;
use crate::widgets::view_cx::ViewCx;
use std::collections::BTreeSet;
use unicode_segmentation::UnicodeSegmentation;
use unicode_width::UnicodeWidthStr;

use ratatui::{
    buffer::Buffer,
    layout::Rect,
    style::{Color, Modifier, Style},
};

use crate::lsp::manifest::ExtensionSummary;
use crate::theme::Theme;

const SECTION_HEADER: Color = Color::Rgb(0xcc, 0xcc, 0xcc); // caption / group headers
const NAME_FG: Color = Color::Rgb(0xff, 0xff, 0xff); // extension display name
const DESC_FG: Color = Color::Rgb(0x79, 0x82, 0x90); // blurb / dim text

/// The toggle switch is a rounded pill: Powerline half-circle caps frame a
/// coloured track, with a round knob slid to the lit (right) or dark (left)
/// side. Wider and more switch-like than a single glyph, and it renders on
/// every Nerd Font (Powerline glyphs are universal).
const SWITCH_CAP_L: char = '\u{e0b6}'; // left half-circle
const SWITCH_CAP_R: char = '\u{e0b4}'; // right half-circle
const SWITCH_OFF_TRACK: Color = Color::Rgb(0x3c, 0x44, 0x4e); // grey track (off)
const SWITCH_KNOB_OFF: Color = Color::Rgb(0xcd, 0xd3, 0xdc); // dim knob (off)
/// Codicon `search` magnifier for the filter box (matches the activity bar's
/// Search icon), and the `close` glyph for the clear (✕) affordance.
const SEARCH_GLYPH: char = '\u{ea6d}';
const CLEAR_GLYPH: char = '\u{ea76}';
/// Codicon `refresh`. A click re-pulls the signed remote index mid-session
/// (the index also refreshes on every launch via stale-while-revalidate).
const REFRESH_GLYPH: char = '\u{eb37}';

/// Each list item is two cells tall: mark + name + toggle on the first line,
/// blurb on the second, like VS Code's two-line extension rows.
const ROW_H: u16 = 2;
/// Narrow sidebars put toggles on the second line so the name can use the
/// full first line without changing the existing row geometry or actions.
const COMPACT_CONTROLS_BELOW: u16 = 42;

fn compact_controls(width: u16) -> bool {
    width < COMPACT_CONTROLS_BELOW
}

/// A stable, opt-in information panel below the list on tall terminals. The
/// list continues to use the exact same row geometry and click targets.
const DETAILS_H: u16 = 7;
const DETAILS_MIN_H: u16 = 36;
const DETAILS_MIN_W: u16 = COMPACT_CONTROLS_BELOW;

/// Return the available layout for the details card; short or narrow sidebars
/// keep their complete height for the existing extension list.
fn details_rect(area: Rect) -> Option<Rect> {
    (area.height >= DETAILS_MIN_H && area.width >= DETAILS_MIN_W).then(|| Rect {
        x: area.x,
        y: area.bottom().saturating_sub(DETAILS_H),
        width: area.width,
        height: DETAILS_H,
    })
}

/// Clip by terminal cell width, not bytes or Rust chars, and make truncated
/// names explicit. Grapheme iteration keeps emoji/combining marks intact.
fn abbreviated_name(name: &str, width: usize) -> String {
    if width == 0 {
        return String::new();
    }
    if UnicodeWidthStr::width(name) <= width {
        return name.to_string();
    }
    let mut out = String::new();
    let mut cells = 0;
    for grapheme in name.graphemes(true) {
        let w = UnicodeWidthStr::width(grapheme);
        if cells + w + 1 > width {
            break;
        }
        out.push_str(grapheme);
        cells += w;
    }
    out.push('…');
    out
}

/// Bounded text layout for a short extension description in the fixed-size
/// details area. The renderer never expands the sidebar or changes row hits.
fn detail_lines(description: &str, width: usize, max_lines: usize) -> Vec<String> {
    let mut lines = Vec::new();
    if width == 0 || max_lines == 0 {
        return lines;
    }
    let mut line = String::new();
    for word in description.split_whitespace() {
        let need = UnicodeWidthStr::width(word);
        let used = UnicodeWidthStr::width(line.as_str());
        if !line.is_empty() && used + 1 + need > width {
            lines.push(line);
            line = String::new();
            if lines.len() == max_lines {
                if let Some(last) = lines.last_mut() {
                    *last = abbreviated_name(last, width.saturating_sub(1));
                    last.push('…');
                }
                return lines;
            }
        }
        if !line.is_empty() {
            line.push(' ');
        }
        line.push_str(word);
    }
    if !line.is_empty() && lines.len() < max_lines {
        lines.push(abbreviated_name(&line, width));
    }
    lines
}

/// Render full extension identity and description in a fixed footer without
/// altering any editor or extension execution paths.
fn draw_details(buf: &mut Buffer, area: Rect, item: &ExtensionItem, theme: Theme, pal: &Palette) {
    let bg = pal.search_bg;
    buf.set_style(area, Style::default().bg(bg));
    let right = area.right().saturating_sub(2);
    let left = area.x + 2;
    let header = if item.vscode {
        "VS CODE MAPPING"
    } else if item.available {
        "AVAILABLE EXTENSION"
    } else if item.builtin {
        "BUILT-IN EXTENSION"
    } else {
        "INSTALLED EXTENSION"
    };
    put_clipped(
        buf,
        left,
        area.y,
        right,
        header,
        Style::default()
            .fg(theme.ui(SECTION_HEADER))
            .bg(bg)
            .add_modifier(Modifier::BOLD),
    );
    let status = if item.available {
        "ADD"
    } else if item.vscode {
        "INFO"
    } else if item.enabled {
        "ON"
    } else {
        "OFF"
    };
    let status_x = right.saturating_sub(status.len() as u16);
    put_clipped(
        buf,
        status_x,
        area.y,
        right,
        status,
        Style::default()
            .fg(pal.accent)
            .bg(bg)
            .add_modifier(Modifier::BOLD),
    );
    put_clipped(
        buf,
        left,
        area.y + 1,
        right,
        &abbreviated_name(&item.name, usize::from(right.saturating_sub(left))),
        Style::default()
            .fg(NAME_FG)
            .bg(bg)
            .add_modifier(Modifier::BOLD),
    );
    put_clipped(
        buf,
        left,
        area.y + 2,
        right,
        &abbreviated_name(&item.id, usize::from(right.saturating_sub(left))),
        Style::default().fg(DESC_FG).bg(bg),
    );
    for (i, line) in detail_lines(
        &item.description,
        usize::from(right.saturating_sub(left)),
        3,
    )
    .iter()
    .enumerate()
    {
        put_clipped(
            buf,
            left,
            area.y + 3 + i as u16,
            right,
            line,
            Style::default().fg(theme.ui(SECTION_HEADER)).bg(bg),
        );
    }
    let stripe = Style::default().fg(pal.accent).bg(bg);
    for y in area.y..area.bottom() {
        buf.set_string(area.x, y, "▎", stripe);
    }
}

/// Cells reserved at the right edge for the toggle pill: 5 for the switch
/// (2 caps + 3 track cells the knob rides on) plus a 1-cell margin. The click zone is everything
/// from `last_switch_left` to the panel edge.
const SWITCH_ZONE: u16 = 6;
/// Cells reserved just left of the switch for a row's uninstall (trash) button,
/// drawn only on removable INSTALLED rows: the glyph plus a 1-cell gap. The
/// click zone is `[last_uninstall_left, last_switch_left)`.
const UNINSTALL_ZONE: u16 = 2;
/// Codicon `trash` (matches the SCM menu's delete icon) — the per-row uninstall
/// affordance so a mouse user has a visible control, not just the Delete key
/// (which on a Mac keyboard is Fn+Delete and easy to miss).
const TRASH_GLYPH: char = '\u{ea81}';

/// The theme-driven colours the panel paints. Resolved once per render from the
/// active [`Theme`] so the Black theme wears the brand teal where the Dark-Blue
/// theme keeps the historical VS Code blue.
struct Palette {
    accent: Color,     // magnifier glyph
    selection: Color,  // selected-row fill
    search_bg: Color,  // filter input fill
    switch_on: Color,  // lit toggle track
    switch_off: Color, // dim toggle track
    knob_off: Color,   // disabled knob ink
}

impl Palette {
    fn for_theme(theme: Theme) -> Self {
        // Each theme declares its own palette; the gradient flag selects the
        // brand chrome (was `theme == Black`). Byte-identical to the old
        // hardcoded values for the two first-party themes.
        Palette {
            accent: theme.accent(),
            selection: theme.selection(),
            search_bg: theme.search_bg(),
            switch_on: theme.button(),
            switch_off: crate::widgets::surface::PlatformStyle::from_theme(theme)
                .map_or(SWITCH_OFF_TRACK, |p| p.control),
            knob_off: crate::widgets::surface::PlatformStyle::from_theme(theme)
                .map_or(SWITCH_KNOB_OFF, |p| p.muted),
        }
    }
}

/// Paint the rounded toggle pill at `(sw_x, y)` over the row background `row_bg`
/// (so the half-circle caps blend into the panel or the selection fill). On =
/// the theme's lit track with the knob to the right; off = a grey track with the
/// knob to the left. Occupies 5 cells: `[cap, track, track, track, cap]`.
///
/// The knob is a full circle glued from two half-circle glyphs in adjacent
/// cells (left half, right half), so it fits its two cells in any font; a single
/// wide glyph spilled out of its cell and was clipped next to a cap. It covers
/// cells 1-2 (off) or 2-3 (on).
fn draw_switch(
    buf: &mut Buffer,
    sw_x: u16,
    y: u16,
    on: bool,
    row_bg: Option<Color>,
    pal: &Palette,
) {
    let track = if on { pal.switch_on } else { pal.switch_off };
    let cap_style = Style::default()
        .fg(track)
        .bg(row_bg.unwrap_or(Color::Reset));
    buf.set_string(sw_x, y, SWITCH_CAP_L.to_string(), cap_style);
    for i in 1..=3 {
        buf.set_string(sw_x + i, y, " ", Style::default().bg(track));
    }
    let (knob_i, knob_fg) = if on {
        (2, NAME_FG)
    } else {
        (1, pal.knob_off)
    };
    let knob_style = Style::default().fg(knob_fg).bg(track);
    buf.set_string(sw_x + knob_i, y, SWITCH_CAP_L.to_string(), knob_style);
    buf.set_string(sw_x + knob_i + 1, y, SWITCH_CAP_R.to_string(), knob_style);
    buf.set_string(sw_x + 4, y, SWITCH_CAP_R.to_string(), cap_style);
}

#[cfg(test)]
fn rgb(c: (u8, u8, u8)) -> Color {
    Color::Rgb(c.0, c.1, c.2)
}

/// The coloured language / file mark for a known extension id (its real
/// ecosystem glyph in its brand colour), or `None` to fall back to a neutral
/// chip. Glyph codepoints verified against the Nerd Fonts glyphnames table.
fn chip_for(id: &str) -> Option<(char, Color)> {
    let (glyph, c) = match id {
        "pdf" => ('\u{f1c1}', (0xe5, 0x25, 0x2a)), // fa-file_pdf, red
        "codeql" => ('Q', (0x21, 0x88, 0xff)),     // the QL mark, GitHub blue
        "csv" => ('\u{eefc}', (0x21, 0xa3, 0x66)), // fa-file_csv, green
        "vim" => ('\u{e62b}', (0x01, 0x97, 0x33)), // custom-vim, green
        "lsp-python" => ('\u{e73c}', (0x37, 0x76, 0xab)), // dev-python, blue
        "lsp-typescript" => ('\u{e8ca}', (0x31, 0x78, 0xc6)), // dev-typescript, blue
        "lsp-rust" => ('\u{e7a8}', (0xce, 0x6a, 0x3a)), // dev-rust, orange
        "lsp-go" => ('\u{e724}', (0x00, 0xad, 0xd8)), // dev-go, cyan
        "lsp-yaml" => ('\u{e8eb}', (0xcb, 0x17, 0x1e)), // dev-yaml, red
        "lsp-json" => ('\u{e80b}', (0xcb, 0xcb, 0x41)), // dev-json, gold
        "lsp-html" => ('\u{e736}', (0xe3, 0x4f, 0x26)), // dev-html5, orange
        "lsp-css" => ('\u{e749}', (0x15, 0x72, 0xb6)), // dev-css3, blue
        "lsp-bash" => ('\u{e760}', (0x4e, 0xaa, 0x25)), // dev-bash, green
        "lsp-toml" => ('\u{e615}', (0x9c, 0x42, 0x21)), // seti-config, toml brown
        "lsp-cpp" => ('\u{e7a3}', (0x00, 0x59, 0x9c)), // dev-cplusplus, C++ blue
        "lsp-lua" => ('\u{e620}', (0x00, 0x00, 0x80)), // seti-lua, blue
        "lsp-markdown" => ('\u{f48a}', (0x51, 0x9a, 0xba)), // oct-markdown, the explorer's .md blue
        "dap-python" => ('\u{eb91}', (0x37, 0x76, 0xab)), // cod-debug_alt, python blue
        "dap-lldb" => ('\u{eb91}', (0xce, 0x6a, 0x3a)), // cod-debug_alt, rust orange
        "dap-js" => ('\u{eb91}', (0xf7, 0xdf, 0x1e)), // cod-debug_alt, JS yellow
        "test-cargo" => ('\u{ea79}', (0xce, 0x6a, 0x3a)), // cod-beaker, rust orange
        "test-pytest" => ('\u{ea79}', (0x37, 0x76, 0xab)), // cod-beaker, python blue
        "test-vitest" => ('\u{ea79}', (0x72, 0x9b, 0x1b)), // cod-beaker, vitest green
        "test-jest" => ('\u{ea79}', (0xc2, 0x13, 0x25)), // cod-beaker, jest red
        "test-go" => ('\u{ea79}', (0x00, 0xad, 0xd8)), // cod-beaker, go blue
        "mcp-fetch" => ('\u{eb01}', (0x4e, 0x9a, 0xff)), // cod-globe, web blue
        "themes" => ('\u{eb5c}', (0xc5, 0x86, 0xc0)), // cod-symbol_color, theme purple
        _ => return None,
    };
    Some((glyph, Color::Rgb(c.0, c.1, c.2)))
}

/// One row in the Extensions list: the manifest's user-facing identity plus the
/// live enabled flag. A plain data projection the app rebuilds each time it
/// shows the panel; the widget owns none of the truth.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ExtensionItem {
    pub id: String,
    pub name: String,
    pub description: String,
    pub builtin: bool,
    pub enabled: bool,
    /// A catalog entry not yet installed: shown under AVAILABLE with an "Add"
    /// affordance instead of an enable/disable toggle. `enabled` is meaningless
    /// for these (they aren't installed yet).
    pub available: bool,
    /// An INSTALLED extension croft may uninstall (a catalog entry it wrote, not
    /// a hand-dropped user manifest). Set by the app, which owns catalog
    /// knowledge; drives the per-row trash button and the Delete handler.
    pub removable: bool,
    /// A VS Code extension the workspace recommends or the user has installed
    /// (#352), shown under FROM VS CODE with what croft has for it. `id` is
    /// the marketplace id, not a croft extension.
    pub vscode: bool,
    /// For a FROM VS CODE row whose equivalent is a catalog entry: the croft
    /// id to install when the user clicks Add. Everything else has none.
    pub install: Option<String>,
}

impl ExtensionItem {
    /// Section rank: BUILT-IN (0) before INSTALLED (1) before AVAILABLE (2)
    /// before FROM VS CODE (3).
    fn group_rank(&self) -> u8 {
        if self.vscode {
            3
        } else if self.available {
            2
        } else if self.builtin {
            0
        } else {
            1
        }
    }
}

/// Project the manifest summaries (bundled + user, already hidden-filtered by
/// [`crate::lsp::manifest::summaries`]) onto the panel's row list, stamping each
/// with its live enabled state: everything is enabled unless its id is in the
/// disabled set. The single place the "disabled = opt-in, default enabled" rule
/// is applied for the list view.
pub fn items_from_summaries(
    summaries: Vec<ExtensionSummary>,
    disabled: &BTreeSet<String>,
) -> Vec<ExtensionItem> {
    summaries
        .into_iter()
        .map(|s| ExtensionItem {
            enabled: !disabled.contains(&s.id),
            id: s.id,
            name: s.name,
            description: s.description,
            builtin: s.builtin,
            available: false,
            removable: false,
            vscode: false,
            install: None,
        })
        .collect()
}

/// Project catalog summaries onto AVAILABLE rows (not installed; the toggle
/// action adds them). Appended after the installed items by the app.
pub fn items_from_available(summaries: Vec<ExtensionSummary>) -> Vec<ExtensionItem> {
    summaries
        .into_iter()
        .map(|s| ExtensionItem {
            enabled: false,
            id: s.id,
            name: s.name,
            description: s.description,
            builtin: false,
            available: true,
            removable: false,
            vscode: false,
            install: None,
        })
        .collect()
}

/// Project VS Code extensions onto FROM VS CODE rows: the marketplace id as
/// the name, and what croft has for it as the blurb. An installable one
/// carries the catalog id its Add installs and reports as `available` so the
/// toggle path treats it as an add; the rest have no control at all.
pub fn items_from_vscode(rows: &[crate::vscode_extensions::Comparison]) -> Vec<ExtensionItem> {
    use crate::vscode_extensions::Status;
    rows.iter()
        .map(|row| {
            let (description, install) = match row.mapping {
                Some(m) if m.status == Status::Builtin => {
                    (format!("built in: {} \u{2014} {}", m.croft, m.note), None)
                }
                Some(m) if m.status == Status::Installable => (
                    format!("install {}: {}", m.croft, m.note),
                    Some(m.croft.to_string()),
                ),
                Some(m) => (format!("no equivalent \u{2014} {}", m.note), None),
                None => (
                    String::from("no equivalent \u{2014} not in croft's table"),
                    None,
                ),
            };
            ExtensionItem {
                id: row.id.clone(),
                name: row.id.clone(),
                description,
                builtin: false,
                enabled: false,
                available: install.is_some(),
                removable: false,
                vscode: true,
                install,
            }
        })
        .collect()
}

pub struct ExtensionsPanel {
    pub last_area: Rect,
    items: Vec<ExtensionItem>,
    /// Local filter query. Narrows the visible list by case-insensitive match on
    /// name / description / id; never searches a remote marketplace (there is
    /// none).
    filter: String,
    /// Caret inside `filter` as a char index; `None` follows the end (#2009).
    filter_caret: Option<usize>,
    /// Selection and scroll index into the *visible* (filtered) list of items
    /// (section headers are not selectable and do not count).
    selected: usize,
    scroll: usize,
    /// Per-rendered-row hit map: `(top y of the row, visible-list index)`, so a
    /// click maps to an item even though section headers interrupt the rows.
    row_hits: Vec<(u16, usize)>,
    /// Left column of the toggle-switch zone, recorded each frame so a click can
    /// be told apart from a plain row select.
    last_switch_left: u16,
    /// Left column of the per-row uninstall (trash) button zone, just left of
    /// the switch. A click in `[last_uninstall_left, last_switch_left)` on a
    /// removable row uninstalls it.
    last_uninstall_left: u16,
    /// The filter input row and its trailing clear (✕) cell, for click routing.
    last_search_area: Rect,
    last_clear_area: Rect,
    /// The refresh (⟳) cell at the right of the filter row, for click routing.
    last_refresh_area: Rect,
    /// Screen cell of the filter caret, captured each render so the app can
    /// drive the host's blinking hardware caret there (matching the Source
    /// Control commit box). `None` when the panel isn't focused.
    caret_cell: Option<(u16, u16)>,
}

impl ExtensionsPanel {
    pub fn new() -> Self {
        Self {
            last_area: Rect::default(),
            items: Vec::new(),
            filter: String::new(),
            filter_caret: None,
            selected: 0,
            scroll: 0,
            row_hits: Vec::new(),
            last_switch_left: u16::MAX,
            last_uninstall_left: u16::MAX,
            last_search_area: Rect::default(),
            last_clear_area: Rect::default(),
            last_refresh_area: Rect::default(),
            caret_cell: None,
        }
    }

    /// Screen position of the filter caret, in absolute terminal coordinates,
    /// for the app to drive the host's blinking hardware caret (mirroring
    /// `SourceControlPanel::cursor_screen_pos`). `None` when the panel isn't
    /// focused or hasn't been laid out yet.
    pub fn cursor_screen_pos(&self, focused: bool) -> Option<(u16, u16)> {
        if !focused {
            return None;
        }
        self.caret_cell
    }

    /// Replace the displayed list, preserving the selection by id where possible
    /// (so a toggle that rebuilds the list doesn't jump the cursor) and clamping
    /// it into the visible range.
    pub fn set_items(&mut self, items: Vec<ExtensionItem>) {
        let prior_id = self.selected_id().map(str::to_string);
        self.items = items;
        if let Some(id) = prior_id {
            let visible = self.visible_indices();
            if let Some(pos) = visible.iter().position(|&i| self.items[i].id == id) {
                self.selected = pos;
            }
        }
        self.clamp();
    }

    /// True when the item matches the current filter (or the filter is empty).
    fn matches(&self, item: &ExtensionItem) -> bool {
        if self.filter.is_empty() {
            return true;
        }
        let q = self.filter.to_lowercase();
        item.name.to_lowercase().contains(&q)
            || item.description.to_lowercase().contains(&q)
            || item.id.to_lowercase().contains(&q)
    }

    /// Indices into `items` that pass the current filter, built-in group first
    /// (BUILT-IN before INSTALLED), preserving order within each group.
    pub(crate) fn visible_indices(&self) -> Vec<usize> {
        let mut v: Vec<usize> = (0..self.items.len())
            .filter(|&i| self.matches(&self.items[i]))
            .collect();
        v.sort_by_key(|&i| self.items[i].group_rank()); // BUILT-IN, INSTALLED, AVAILABLE
        v
    }

    fn visible_len(&self) -> usize {
        self.items.iter().filter(|i| self.matches(i)).count()
    }

    /// Keep `selected` / `scroll` within the visible list after a filter or
    /// content change.
    fn clamp(&mut self) {
        let len = self.visible_len();
        if self.selected >= len {
            self.selected = len.saturating_sub(1);
        }
        if self.scroll > self.selected {
            self.scroll = self.selected;
        }
    }

    /// The rows as last set, for callers that want to read the projection back.
    pub fn items(&self) -> &[ExtensionItem] {
        &self.items
    }

    /// The selected row itself.
    pub fn selected_item(&self) -> Option<&ExtensionItem> {
        let visible = self.visible_indices();
        visible.get(self.selected).map(|&i| &self.items[i])
    }

    /// For a FROM VS CODE row with an installable equivalent, the croft
    /// catalog id its Add installs; `None` for every other row.
    pub fn selected_install_target(&self) -> Option<&str> {
        self.selected_item().and_then(|it| it.install.as_deref())
    }

    pub fn selected_id(&self) -> Option<&str> {
        self.visible_indices()
            .get(self.selected)
            .map(|&i| self.items[i].id.as_str())
    }

    /// Whether the selected row is an AVAILABLE catalog entry — so the app
    /// treats its toggle as "add" (install) rather than enable/disable.
    pub fn selected_available(&self) -> bool {
        self.visible_indices()
            .get(self.selected)
            .map(|&i| self.items[i].available)
            .unwrap_or(false)
    }

    /// Whether the selected row is an INSTALLED extension (not built-in, not an
    /// AVAILABLE catalog row) — the only rows eligible for uninstall. The app
    /// further restricts removal to catalog-sourced ids so it never deletes a
    /// hand-dropped user manifest.
    pub fn selected_removable(&self) -> bool {
        self.visible_indices()
            .get(self.selected)
            .map(|&i| !self.items[i].builtin && !self.items[i].available)
            .unwrap_or(false)
    }

    /// `idx` is a position in the *visible* list.
    pub fn select(&mut self, idx: usize) {
        if idx < self.visible_len() {
            self.selected = idx;
        }
    }

    pub fn move_up(&mut self) {
        self.selected = self.selected.saturating_sub(1);
        if self.selected < self.scroll {
            self.scroll = self.selected;
        }
    }

    pub fn move_down(&mut self) {
        if self.selected + 1 < self.visible_len() {
            self.selected += 1;
        }
    }

    pub fn scroll_down(&mut self, n: usize) {
        let max = self.visible_len().saturating_sub(1);
        self.scroll = (self.scroll + n).min(max);
    }

    pub fn scroll_up(&mut self, n: usize) {
        self.scroll = self.scroll.saturating_sub(n);
    }

    #[cfg(test)]
    pub fn filter_text(&self) -> &str {
        &self.filter
    }

    pub fn filter_caret(&self) -> usize {
        crate::widgets::line_edit::opt_caret(&self.filter, self.filter_caret)
    }

    pub fn move_filter_caret(&mut self, step: impl FnOnce(&str, usize) -> usize) {
        crate::widgets::line_edit::walk_opt(&self.filter, &mut self.filter_caret, step);
    }

    pub fn push_filter_char(&mut self, c: char) {
        let mut buf = [0u8; 4];
        let s = c.encode_utf8(&mut buf);
        if crate::widgets::line_edit::edit_opt(&mut self.filter, &mut self.filter_caret, |t, at| {
            crate::widgets::line_edit::insert_at(t, at, s)
        }) {
            self.clamp();
        }
    }

    pub fn backspace_filter(&mut self, word: bool) {
        if crate::widgets::line_edit::edit_opt(&mut self.filter, &mut self.filter_caret, |t, at| {
            crate::widgets::line_edit::delete_before(t, at, word)
        }) {
            self.clamp();
        }
    }

    /// Clear the filter, returning whether there was anything to clear (so the
    /// caller can let an already-empty `Esc` fall through to leaving the view).
    pub fn clear_filter(&mut self) -> bool {
        if self.filter.is_empty() {
            return false;
        }
        self.filter.clear();
        self.filter_caret = None;
        self.clamp();
        true
    }

    pub fn filter_is_empty(&self) -> bool {
        self.filter.is_empty()
    }

    /// Map a click at screen row `y` to the visible-list index drawn there, or
    /// `None` when the click missed the rendered rows.
    pub fn row_at(&self, y: u16) -> Option<usize> {
        self.row_hits
            .iter()
            .find(|(ry, _)| y >= *ry && y < ry + ROW_H)
            .map(|(_, idx)| *idx)
    }

    /// Whether the click landed on a row's toggle switch (the right-edge zone),
    /// as opposed to elsewhere on the row, which just selects it.
    pub fn click_action(&self, x: u16, y: u16) -> bool {
        self.row_at(y).is_some() && x >= self.last_switch_left && x < self.last_area.right()
    }

    /// The item drawn at visible-list index `vis_idx` (as returned by
    /// [`Self::row_at`]), for hover-tooltip resolution. The app reads its flags
    /// to pick the right tooltip text without the panel needing catalog
    /// knowledge.
    pub fn item_at(&self, vis_idx: usize) -> Option<&ExtensionItem> {
        self.visible_indices().get(vis_idx).map(|&i| &self.items[i])
    }

    /// Whether the click landed on a removable row's trash button (the small
    /// zone just left of the switch). Only true for rows flagged `removable`,
    /// so a click on a built-in or AVAILABLE row never reads as uninstall.
    pub fn click_uninstall(&self, x: u16, y: u16) -> bool {
        let Some(idx) = self.row_at(y) else {
            return false;
        };
        let removable = self.item_at(idx).map(|it| it.removable).unwrap_or(false);
        removable && x >= self.last_uninstall_left && x < self.last_switch_left
    }

    /// Whether the click landed on the filter's clear (✕) button.
    pub fn click_clear(&self, x: u16, y: u16) -> bool {
        let r = self.last_clear_area;
        r.width > 0 && x >= r.x && x < r.x + r.width && y >= r.y && y < r.y + r.height
    }

    /// Whether the click landed on the refresh (⟳) button.
    pub fn click_refresh(&self, x: u16, y: u16) -> bool {
        let r = self.last_refresh_area;
        r.width > 0 && x >= r.x && x < r.x + r.width && y >= r.y && y < r.y + r.height
    }
}

impl Default for ExtensionsPanel {
    fn default() -> Self {
        Self::new()
    }
}

impl ExtensionsPanel {
    /// Draw the view into `area` with this frame's [`ViewCx`].
    pub fn draw(&mut self, cx: &ViewCx, area: Rect, buf: &mut Buffer) {
        self.last_area = area;
        self.row_hits.clear();
        self.last_switch_left = u16::MAX;
        self.last_search_area = Rect::default();
        self.last_clear_area = Rect::default();
        self.last_refresh_area = Rect::default();
        self.caret_cell = None;
        if area.width == 0 || area.height == 0 {
            return;
        }
        let right = area.x + area.width;
        let bottom = area.y + area.height;
        let pal = Palette::for_theme(cx.theme);

        // Header caption.
        let visible_total = self.visible_len();
        let count = if visible_total == self.items.len() {
            format!("{} total", self.items.len())
        } else {
            format!("{}/{} shown", visible_total, self.items.len())
        };
        let count_w = UnicodeWidthStr::width(count.as_str()) as u16;
        if area.width > count_w + 14 {
            put_clipped(
                buf,
                right.saturating_sub(count_w + 1),
                area.y,
                right,
                &count,
                Style::default().fg(DESC_FG),
            );
        }
        put_clipped(
            buf,
            area.x + 1,
            area.y,
            right,
            "EXTENSIONS",
            Style::default()
                .fg(cx.theme.ui(SECTION_HEADER))
                .add_modifier(Modifier::BOLD),
        );

        // Filter input row: a filled box with a magnifier, the query (or a dim
        // placeholder), and a trailing clear (✕) when non-empty.
        let search_y = area.y + 1;
        if search_y < bottom {
            let box_rect = Rect {
                x: area.x + 1,
                y: search_y,
                width: area.width.saturating_sub(2),
                height: 1,
            };
            self.last_search_area = box_rect;
            if !crate::widgets::surface::paint_platform_input(
                buf,
                box_rect,
                cx.theme,
                cx.focused,
            ) {
                buf.set_style(box_rect, Style::default().bg(pal.search_bg));
            }
            let x = put_clipped(
                buf,
                box_rect.x + 1,
                search_y,
                right,
                &format!("{SEARCH_GLYPH} "),
                Style::default().fg(pal.accent).bg(pal.search_bg),
            );
            let box_right = box_rect.x + box_rect.width;
            // Refresh (⟳) icon at the far right of the row, always shown: a click
            // re-pulls the signed remote index without restarting croft.
            let refresh_x = box_right.saturating_sub(2);
            buf.set_string(
                refresh_x,
                search_y,
                REFRESH_GLYPH.to_string(),
                Style::default().fg(pal.accent).bg(pal.search_bg),
            );
            self.last_refresh_area = Rect {
                x: refresh_x,
                y: search_y,
                width: 1,
                height: 1,
            };
            // The query/clear area ends just before the refresh icon.
            let text_right = refresh_x.saturating_sub(1);
            if self.filter.is_empty() {
                put_clipped(
                    buf,
                    x,
                    search_y,
                    text_right,
                    "Filter extensions\u{2026}",
                    Style::default().fg(DESC_FG).bg(pal.search_bg),
                );
                // Caret sits at the text start so the user sees where typing
                // lands even before the first character, like the commit box.
                if cx.focused {
                    self.caret_cell = Some((x.min(text_right), search_y));
                }
            } else {
                let clear_x = text_right.saturating_sub(1);
                let avail = usize::from(clear_x.saturating_sub(x));
                let caret_x = if avail > 0 {
                    let win =
                        crate::widgets::line_edit::window(&self.filter, self.filter_caret(), avail);
                    let shown = crate::widgets::line_edit::visible_slice(&self.filter, win);
                    put_clipped(
                        buf,
                        x,
                        search_y,
                        clear_x,
                        shown,
                        Style::default().fg(NAME_FG).bg(pal.search_bg),
                    );
                    x.saturating_add(win.caret_cell as u16).min(clear_x)
                } else {
                    x.min(clear_x)
                };
                // Caret rides at the active edit point (clamped before the
                // clear glyph) so the app can blink the host's hardware caret
                // there instead of leaving the field cursor-less.
                if cx.focused {
                    self.caret_cell = Some((caret_x, search_y));
                }
                buf.set_string(
                    clear_x,
                    search_y,
                    CLEAR_GLYPH.to_string(),
                    Style::default().fg(DESC_FG).bg(pal.search_bg),
                );
                self.last_clear_area = Rect {
                    x: clear_x,
                    y: search_y,
                    width: 1,
                    height: 1,
                };
            }
        }

        // Content begins below the search box. On tall sidebars a fixed
        // details card keeps full names readable when list rows are clipped.
        let details = details_rect(area);
        let content_bottom = details.map(|r| r.y.saturating_sub(1)).unwrap_or(bottom);
        let mut y = area.y + 3;
        if y >= content_bottom {
            return;
        }
        let compact = compact_controls(area.width);
        let sw_x = right.saturating_sub(SWITCH_ZONE);
        self.last_switch_left = sw_x;
        // The trash button sits just left of the switch; same column on every
        // removable row, so record it once. The click zone is bounded by the
        // switch on its right.
        let uninstall_x = sw_x.saturating_sub(UNINSTALL_ZONE);
        self.last_uninstall_left = uninstall_x;

        let visible = self.visible_indices();
        let tones = crate::theme::tones(cx.theme);
        let mut prev_group: Option<u8> = None;
        for (vis_idx, &item_idx) in visible.iter().enumerate().skip(self.scroll) {
            let item = &self.items[item_idx];

            // Section header whenever the group changes (or on the first shown
            // row). One row tall, dim small-caps, like VS Code's BUILT-IN list.
            if prev_group != Some(item.group_rank()) {
                if y + 1 >= content_bottom {
                    break;
                }
                let label = match item.group_rank() {
                    0 => "BUILT-IN",
                    1 => "INSTALLED",
                    2 => "AVAILABLE",
                    _ => "FROM VS CODE",
                };
                put_clipped(
                    buf,
                    area.x + 1,
                    y,
                    right,
                    label,
                    Style::default()
                        .fg(crate::widgets::surface::PlatformStyle::from_theme(cx.theme)
                            .map_or(DESC_FG, |p| p.accent))
                        .add_modifier(Modifier::BOLD),
                );
                prev_group = Some(item.group_rank());
                y += 1;
            }
            if y + ROW_H > content_bottom {
                break;
            }

            let is_selected = vis_idx == self.selected;
            let row_rect = Rect {
                x: area.x,
                y,
                width: area.width,
                height: ROW_H,
            };
            let row_bg = if is_selected {
                Some(match tones {
                    // Croft Loch: the side bar's one selected-row band,
                    // greyed while another pane has the keyboard (#2862), as
                    // the Explorer's and Search's rows are.
                    Some(t) => crate::gradient::rgb_color(
                        crate::widgets::surface::selected_row_fill(t, t.chrome, cx.focused),
                    ),
                    None => pal.selection,
                })
            } else {
                crate::widgets::hover::row_hover_bg(row_rect, cx.pointer, cx.theme)
            };
            match (is_selected, tones) {
                (true, Some(t)) => crate::widgets::surface::paint_selected_row(
                    buf, row_rect, t, t.chrome, cx.focused,
                ),
                _ => {
                    if let Some(bg) = row_bg {
                        buf.set_style(row_rect, Style::default().bg(bg));
                    }
                }
            }

            let platform = crate::widgets::surface::PlatformStyle::from_theme(cx.theme);
            let text_fg = platform.map_or(NAME_FG, |p| p.text);
            let muted_fg = platform.map_or(DESC_FG, |p| p.muted);
            let name_fg = if item.enabled { text_fg } else { muted_fg };
            let mut name_style = Style::default().fg(name_fg).add_modifier(Modifier::BOLD);
            let mut desc_style = Style::default().fg(muted_fg);
            if !compact {
                desc_style = desc_style.add_modifier(Modifier::ITALIC);
            }
            if let Some(bg) = row_bg {
                name_style = name_style.bg(bg);
                desc_style = desc_style.bg(bg);
            }

            // Compact sidebars give the name an entire line. Wider panels
            // retain the established inline toggle layout.
            let name_right = if compact {
                right.saturating_sub(1)
            } else if item.removable {
                uninstall_x.saturating_sub(1)
            } else {
                sw_x.saturating_sub(1)
            };
            let controls_y = if compact { y + 1 } else { y };
            let (chip, chip_color) =
                chip_for(&item.id).unwrap_or(('\u{25c6}', cx.theme.ui(ICON_CHIP_FALLBACK)));
            let mut chip_style = Style::default().fg(chip_color);
            if let Some(bg) = row_bg {
                chip_style = chip_style.bg(bg);
            }
            let x = put_clipped(
                buf,
                area.x + 1,
                y,
                name_right,
                &format!("{chip} "),
                chip_style,
            );
            put_clipped(
                buf,
                x,
                y,
                name_right,
                &abbreviated_name(&item.name, usize::from(name_right.saturating_sub(x))),
                name_style,
            );

            // Installed rows get an enable/disable switch; AVAILABLE catalog
            // rows get a "+ Add" affordance in the same hit zone (toggling it
            // installs the entry rather than enabling it).
            if item.available {
                let add_style = Style::default()
                    .fg(pal.accent)
                    .bg(row_bg.unwrap_or(Color::Reset))
                    .add_modifier(Modifier::BOLD);
                put_clipped(buf, sw_x, controls_y, right, "+Add", add_style);
            } else if !item.vscode {
                draw_switch(buf, sw_x, controls_y, item.enabled, row_bg, &pal);
            }
            // A FROM VS CODE row with nothing to install has no control: the
            // blurb is the whole answer.

            // Removable (catalog) rows get a visible trash button just left of
            // the switch, so a mouse user has an uninstall control without the
            // Delete key (Fn+Delete on a Mac, easy to miss).
            if item.removable {
                // The logo orange — the warm complement to the teal brand
                // gradient — marks the destructive uninstall control.
                let trash_style = Style::default()
                    .fg(crate::theme::BRAND_ORANGE)
                    .bg(row_bg.unwrap_or(Color::Reset));
                buf.set_string(uninstall_x, controls_y, TRASH_GLYPH.to_string(), trash_style);
            }

            // Line 2: the description never paints beneath compact controls.
            let line2_y = y + 1;
            let description_right = if compact {
                if item.removable {
                    uninstall_x.saturating_sub(1)
                } else {
                    sw_x.saturating_sub(1)
                }
            } else {
                right
            };
            put_clipped(
                buf,
                area.x + 3,
                line2_y,
                description_right,
                &item.description,
                desc_style,
            );

            self.row_hits.push((y, vis_idx));
            y += ROW_H;
        }

        if let Some(details) = details {
            // Hovering a row previews it, while keyboard selection is the
            // fallback. The footer itself has no clickable actions.
            let hover_item = cx.pointer.and_then(|(x, y)| {
                (x >= area.x && x < right)
                    .then(|| self.row_at(y))
                    .flatten()
                    .and_then(|index| self.item_at(index))
            });
            if let Some(item) = hover_item.or_else(|| self.selected_item()) {
                draw_details(buf, details, item, cx.theme, &pal);
            }
        }
    }
}

/// Neutral chip colour for an extension with no known language/file mark.
const ICON_CHIP_FALLBACK: Color = Color::Rgb(0x6c, 0x7d, 0x9c);

#[cfg(test)]
mod tests {
    use super::*;

    fn items() -> Vec<ExtensionItem> {
        vec![
            ExtensionItem {
                id: "pdf".into(),
                name: "PDF Viewer".into(),
                description: "Render PDF files inline".into(),
                builtin: true,
                enabled: true,
                available: false,
                removable: false,
                vscode: false,
                install: None,
            },
            ExtensionItem {
                id: "csv".into(),
                name: "CSV Viewer".into(),
                description: "Tabular view of delimited files".into(),
                builtin: true,
                enabled: false,
                available: false,
                removable: false,
                vscode: false,
                install: None,
            },
            ExtensionItem {
                id: "vim".into(),
                name: "Vim".into(),
                description: "Modal editing".into(),
                builtin: true,
                enabled: true,
                available: false,
                removable: false,
                vscode: false,
                install: None,
            },
        ]
    }

    fn render(panel: &mut ExtensionsPanel, cx: &ViewCx, w: u16, h: u16) -> (Buffer, String) {
        let area = Rect {
            x: 0,
            y: 0,
            width: w,
            height: h,
        };
        let mut buf = Buffer::empty(area);
        panel.draw(cx, area, &mut buf);
        let mut dump = String::new();
        for y in 0..h {
            for x in 0..w {
                dump.push_str(buf[(x, y)].symbol());
            }
            dump.push('\n');
        }
        (buf, dump)
    }

    /// Sections sort BUILT-IN, INSTALLED, AVAILABLE, then FROM VS CODE (#352);
    /// AVAILABLE and installable VS Code rows expose `+Add` and report their
    /// install targets, while built-in and unmapped VS Code rows do not.
    #[test]
    fn section_order_and_from_vscode_controls() {
        let mut panel = ExtensionsPanel::new();
        let mut its = items();
        // Push AVAILABLE and FROM VS CODE before INSTALLED to verify group-rank sorting.
        its.extend(items_from_available(vec![ExtensionSummary {
            id: "mcp-time".into(),
            name: "Time".into(),
            description: "Current time".into(),
            builtin: false,
        }]));
        its.extend(items_from_vscode(&[
            crate::vscode_extensions::Comparison {
                id: "rust-lang.rust-analyzer".into(),
                mapping: Some(&crate::vscode_extensions::Mapping {
                    vscode: "rust-lang.rust-analyzer",
                    croft: "lsp-rust",
                    status: crate::vscode_extensions::Status::Builtin,
                    note: "rust-analyzer ships built in",
                }),
            },
            crate::vscode_extensions::Comparison {
                id: "acme.fetcher".into(),
                mapping: Some(&crate::vscode_extensions::Mapping {
                    vscode: "acme.fetcher",
                    croft: "mcp-fetch",
                    status: crate::vscode_extensions::Status::Installable,
                    note: "the Web Fetch MCP server",
                }),
            },
            crate::vscode_extensions::Comparison {
                id: "nobody.nothing".into(),
                mapping: None,
            },
        ]));
        its.push(ExtensionItem {
            id: "custom-ext".into(),
            name: "Custom".into(),
            description: "User-installed extension".into(),
            builtin: false,
            enabled: true,
            available: false,
            removable: false,
            vscode: false,
            install: None,
        });
        panel.set_items(its);

        let ids: Vec<&str> = panel
            .visible_indices()
            .into_iter()
            .map(|i| panel.items[i].id.as_str())
            .collect();
        assert_eq!(
            ids,
            [
                "pdf",
                "csv",
                "vim",
                "custom-ext",
                "mcp-time",
                "rust-lang.rust-analyzer",
                "acme.fetcher",
                "nobody.nothing",
            ],
            "sections sort BUILT-IN -> INSTALLED -> AVAILABLE -> FROM VS CODE"
        );

        let (_buf, text) = render(&mut panel, &ViewCx::default(), 60, 30);
        for expected in [
            "BUILT-IN",
            "INSTALLED",
            "AVAILABLE",
            "FROM VS CODE",
            "built in",
            "no equivalent",
        ] {
            assert!(text.contains(expected), "missing {expected}:\n{text}");
        }
        assert_eq!(
            text.matches("+Add").count(),
            2,
            "only the AVAILABLE row and the installable VS Code row offer +Add:\n{text}"
        );

        panel.select(4);
        assert_eq!(panel.selected_id(), Some("mcp-time"));
        assert!(
            panel.selected_available(),
            "catalog row reports available so its toggle installs"
        );
        assert_eq!(panel.selected_install_target(), None);

        panel.select(6);
        assert_eq!(panel.selected_id(), Some("acme.fetcher"));
        assert!(panel.selected_available());
        assert_eq!(panel.selected_install_target(), Some("mcp-fetch"));

        panel.move_up();
        assert_eq!(panel.selected_id(), Some("rust-lang.rust-analyzer"));
        assert!(!panel.selected_available());
        assert_eq!(
            panel.selected_install_target(),
            None,
            "a built-in VS Code row installs nothing"
        );
    }

    /// Pointer hit-testing covers row mapping below section headers, switch
    /// bounds (stopped at the panel's right edge), per-row uninstall trash
    /// zones, the refresh button, and the conditional filter clear button.
    #[test]
    fn click_hit_zones_for_rows_switch_trash_refresh_and_clear() {
        let mut panel = ExtensionsPanel::new();
        let mut its = items();
        its.push(ExtensionItem {
            id: "mcp-fetch".into(),
            name: "Web Fetch".into(),
            description: "Fetch a URL".into(),
            builtin: false,
            enabled: true,
            available: false,
            removable: true,
            vscode: false,
            install: None,
        });
        panel.set_items(its);
        let (_buf, text) = render(&mut panel, &ViewCx::default(), 44, 24);
        assert!(
            text.contains(TRASH_GLYPH),
            "a removable row must paint a trash button"
        );

        // Row mapping: two lines per item; section header above is inert.
        let y0 = panel.row_hits[0].0;
        assert_eq!(panel.row_at(y0), Some(0), "first line of row 0");
        assert_eq!(panel.row_at(y0 + 1), Some(0), "second line still row 0");
        assert_eq!(panel.row_at(y0 + 2), Some(1), "next item");
        assert_eq!(
            panel.row_at(y0 - 1),
            None,
            "section header above row 0 is not a row"
        );

        // Switch hit zone: right-side toggle only, bounded by the panel's right
        // edge so columns into the neighbouring terminal pane never match.
        let sw_x = panel.last_switch_left;
        let panel_right = panel.last_area.right();
        assert!(panel.click_action(sw_x, y0), "switch start toggles");
        assert!(
            panel.click_action(panel_right.saturating_sub(1), y0),
            "last column inside panel is still the switch"
        );
        assert!(
            !panel.click_action(1, y0),
            "left edge selects, it is not the toggle"
        );
        assert!(
            !panel.click_action(panel_right, y0),
            "column at panel right edge is outside the switch"
        );
        assert!(
            !panel.click_action(panel_right + 30, y0),
            "columns past the panel into the terminal are never the switch"
        );

        // Uninstall (trash) zone: active only on removable rows, distinct from switch.
        let row_y = |id: &str| {
            (0..24u16).find(|&y| {
                panel
                    .row_at(y)
                    .and_then(|idx| panel.item_at(idx))
                    .is_some_and(|it| it.id == id)
            })
        };
        let removable_y = row_y("mcp-fetch").expect("removable row rendered");
        let builtin_y = row_y("pdf").expect("built-in row rendered");
        let trash_x = panel.last_uninstall_left;
        assert!(
            panel.click_uninstall(trash_x, removable_y),
            "trash zone uninstalls the removable row"
        );
        assert!(
            !panel.click_uninstall(sw_x, removable_y),
            "switch is not the trash zone"
        );
        assert!(
            !panel.click_uninstall(trash_x, builtin_y),
            "built-in rows are not removable"
        );

        // Refresh button: renders and hit-tests only its own cell.
        let r = panel.last_refresh_area;
        assert!(r.width > 0, "refresh icon must render");
        assert!(panel.click_refresh(r.x, r.y), "refresh cell triggers");
        assert!(
            !panel.click_refresh(r.x.saturating_sub(3), r.y),
            "left of refresh icon does not"
        );
        assert!(!panel.click_refresh(r.x, r.y + 2), "different row does not");

        // Clear button: absent when empty, laid out and hit-testable once typed.
        assert_eq!(
            panel.last_clear_area,
            Rect::default(),
            "no clear button while filter is empty"
        );
        panel.push_filter_char('p');
        let _ = render(&mut panel, &ViewCx::default(), 44, 24);
        let c = panel.last_clear_area;
        assert!(c.width > 0, "non-empty filter lays out a clear button");
        assert!(panel.click_clear(c.x, c.y), "clear button hit-tests");
    }

    /// Chrome, pill toggle switches (caps, lit/off tracks, two-half-circle
    /// knob placement), and selection fill follow the active theme.
    #[test]
    fn renders_chrome_pill_switches_and_theme_palettes() {
        let mut panel = ExtensionsPanel::new();
        panel.set_items(items());
        panel.select(0);

        let black_cx = ViewCx {
            theme: Theme::BLACK,
            ..ViewCx::default()
        };
        let (buf, dump) = render(&mut panel, &black_cx, 44, 16);
        for expected in [
            "EXTENSIONS",
            "Filter extensions",
            "BUILT-IN",
            "PDF Viewer",
            "CSV Viewer",
        ] {
            assert!(dump.contains(expected), "missing {expected}:\n{dump}");
        }
        assert!(
            !dump.contains("Enabled"),
            "no 'Enabled' word label:\n{dump}"
        );
        assert!(
            !dump.contains("Disabled"),
            "no 'Disabled' word label:\n{dump}"
        );

        let sw_x = panel.last_switch_left;
        let y0 = panel.row_hits[0].0;
        let y1 = panel.row_hits[1].0;
        assert_eq!(
            buf[(sw_x + 1, y0)].style().bg,
            Some(rgb(crate::gradient::PRIMARY_BTN_BG)),
            "enabled row pill track is the lit colour"
        );
        assert_eq!(
            buf[(sw_x + 1, y1)].style().bg,
            Some(SWITCH_OFF_TRACK),
            "disabled row pill track is grey"
        );
        // Row 0 is enabled (knob at cells 2-3), row 1 is disabled (cells 1-2).
        for (row, left) in [(0usize, 2u16), (1, 1)] {
            let y = panel.row_hits[row].0;
            let sym = |i: u16| buf[(sw_x + i, y)].symbol().chars().next();
            assert_eq!(sym(left), Some(SWITCH_CAP_L), "row {row}: knob left half");
            assert_eq!(
                sym(left + 1),
                Some(SWITCH_CAP_R),
                "row {row}: knob right half"
            );
            assert_eq!(sym(0), Some(SWITCH_CAP_L), "row {row}: pill left cap");
            assert_eq!(sym(4), Some(SWITCH_CAP_R), "row {row}: pill right cap");
        }
        assert_eq!(
            buf[(2, y0)].style().bg,
            Some(rgb(crate::gradient::POPUP_SEL_BG)),
            "Black theme selection is the brand teal"
        );

        let dark_blue_cx = ViewCx {
            theme: Theme::DARK_BLUE,
            ..ViewCx::default()
        };
        let (buf, _) = render(&mut panel, &dark_blue_cx, 44, 16);
        let y0 = panel.row_hits[0].0;
        assert_eq!(
            buf[(2, y0)].style().bg,
            Some(Color::Rgb(0x09, 0x4d, 0x77)),
            "Dark-Blue theme selection is the historical blue"
        );
    }

    /// Croft Loch: the selected extension wears the side bar's one
    /// selected-row anatomy (#2862): the accent band with the bar in the
    /// left padding while Extensions has the keyboard, and the grey band
    /// without the bar once another pane takes it, as VS Code dims an
    /// unfocused list's selection.
    #[test]
    fn the_selected_row_greys_when_another_pane_has_the_keyboard() {
        use crate::theme::tones;
        use crate::widgets::surface::{ROW_BAR, selected_row_fill};
        let mut cx = ViewCx::default();
        let mut panel = ExtensionsPanel::new();
        let t = tones(cx.theme).expect("the default theme is Croft Loch");
        panel.set_items(items());
        let row_of = |dump: &str, name: &str| {
            dump.lines()
                .position(|l| l.contains(name))
                .unwrap_or_else(|| panic!("{name} drawn:\n{dump}")) as u16
        };

        cx.focused = true;
        let (buf, dump) = render(&mut panel, &cx, 44, 16);
        let y = row_of(&dump, "PDF Viewer");
        assert_eq!(buf[(0, y)].symbol(), ROW_BAR, "the bar in the padding");
        assert_eq!(buf[(0, y)].fg, t.accent());
        let band = crate::gradient::rgb_color(selected_row_fill(t, t.chrome, true));
        assert_eq!(buf[(10, y)].bg, band, "the focused band");

        cx.focused = false;
        let (buf, dump) = render(&mut panel, &cx, 44, 16);
        let y = row_of(&dump, "PDF Viewer");
        assert_ne!(buf[(0, y)].symbol(), ROW_BAR, "no bar without focus");
        let grey = crate::gradient::rgb_color(selected_row_fill(t, t.chrome, false));
        assert_eq!(buf[(10, y)].bg, grey, "the grey band without focus");
        assert_eq!(buf[(10, y + 1)].bg, grey, "both of the row's lines");
    }

    /// Filter input narrows rows case-insensitively across id/name/description,
    /// clears idempotently, and drives the hardware caret only when focused.
    #[test]
    fn filter_matching_clear_and_hardware_caret() {
        let mut panel = ExtensionsPanel::new();
        panel.set_items(items());
        let focused_cx = ViewCx {
            focused: true,
            ..ViewCx::default()
        };

        let _ = render(&mut panel, &focused_cx, 44, 16);
        let (cx0, cy0) = panel
            .cursor_screen_pos(true)
            .expect("focused empty filter shows where typing will land");
        assert_eq!(cy0, panel.last_search_area.y, "caret rides the filter row");

        for c in "csv".chars() {
            panel.push_filter_char(c);
        }
        assert_eq!(panel.visible_len(), 1, "only csv matches");
        assert_eq!(panel.selected_id(), Some("csv"), "selection tracks filter");
        let _ = render(&mut panel, &focused_cx, 44, 16);
        let (cx1, _) = panel.cursor_screen_pos(true).expect("caret after typing");
        assert!(cx1 > cx0, "caret advances past typed characters");

        assert!(panel.clear_filter());
        assert_eq!(panel.visible_len(), 3);
        assert!(!panel.clear_filter(), "second clear is a no-op");

        for c in "MODAL".chars() {
            panel.push_filter_char(c);
        }
        assert_eq!(
            panel.selected_id(),
            Some("vim"),
            "matches blurb 'Modal editing' case-insensitively"
        );

        let unfocused_cx = ViewCx::default();
        let _ = render(&mut panel, &unfocused_cx, 44, 16);
        assert!(
            panel.cursor_screen_pos(false).is_none(),
            "an unfocused panel must not claim the hardware caret"
        );
    }

    /// Keyboard navigation clamps at both ends and `set_items` preserves the
    /// selected id across list rebuilds.
    #[test]
    fn long_extension_names_show_ellipsis_without_overwriting_controls() {
        let mut panel = ExtensionsPanel::new();
        panel.set_items(vec![ExtensionItem {
            id: "long".into(),
            name: "Very Long Extension Name That Must Be Truncated".into(),
            description: "A lengthy description".into(),
            builtin: true,
            enabled: true,
            available: false,
            removable: false,
            vscode: false,
            install: None,
        }]);
        let (buf, text) = render(&mut panel, &ViewCx::default(), 28, 16);
        let y = panel.row_hits[0].0;
        assert!(text.contains('…'), "truncated name must show ellipsis");
        assert_eq!(
            buf[(panel.last_switch_left + 4, y + 1)].symbol().chars().next(),
            Some(SWITCH_CAP_R),
            "the switch cap must remain visible below a long name"
        );
    }

    #[test]
    fn narrow_sidebar_does_not_reserve_seven_rows_for_details() {
        assert!(details_rect(Rect::new(0, 0, 34, 50)).is_none());
        assert!(details_rect(Rect::new(0, 0, 44, 50)).is_some());
    }

    /// Narrow sidebars keep names readable while the existing click targets
    /// and controls remain active.
    #[test]
    fn compact_sidebar_moves_controls_below_names_without_losing_hit_targets() {
        let mut panel = ExtensionsPanel::new();
        panel.set_items(vec![
            ExtensionItem {
                id: "lsp-python".into(),
                name: "Python Language Tools".into(),
                description: "Python analysis and completion".into(),
                builtin: true,
                enabled: true,
                available: false,
                removable: false,
                vscode: false,
                install: None,
            },
            ExtensionItem {
                id: "custom".into(),
                name: "Custom Extension".into(),
                description: "An installed plugin".into(),
                builtin: false,
                enabled: true,
                available: false,
                removable: true,
                vscode: false,
                install: None,
            },
        ]);
        let (buf, dump) = render(&mut panel, &ViewCx::default(), 34, 20);
        assert!(dump.contains("Python Language Tools"), "name should fit: {dump}");
        let first = panel.row_hits[0].0;
        let sw_x = panel.last_switch_left;
        assert_ne!(buf[(sw_x + 4, first)].symbol(), SWITCH_CAP_R.to_string());
        assert_eq!(
            buf[(sw_x + 4, first + 1)].symbol(),
            SWITCH_CAP_R.to_string(),
            "control is on the second line"
        );
        assert!(panel.click_action(sw_x + 2, first + 1));
        assert_eq!(panel.row_at(first + 1), Some(0));
        let second = panel.row_hits[1].0;
        assert!(panel.click_uninstall(panel.last_uninstall_left, second + 1));
        assert_eq!(
            buf[(panel.last_uninstall_left, second + 1)].symbol(),
            TRASH_GLYPH.to_string(),
            "uninstall remains visible in compact mode"
        );
    }

    #[test]
    fn tall_sidebars_show_hovered_and_selected_extension_details() {
        let mut panel = ExtensionsPanel::new();
        panel.set_items(items());
        let mut cx = ViewCx::default();
        let (_, text) = render(&mut panel, &cx, 44, 40);
        assert!(text.contains("BUILT-IN EXTENSION"), "details header");
        assert!(text.contains("Render PDF files inline"), "selected details");
        let footer = details_rect(Rect::new(0, 0, 44, 40)).unwrap();
        for y in footer.y..footer.bottom() {
            assert_eq!(panel.row_at(y), None, "footer never acts as a list row");
        }
        panel.select(2);
        let (_, text) = render(&mut panel, &cx, 44, 40);
        assert!(text.contains("Modal editing"), "selection updates details");
        cx.pointer = Some((5, panel.row_hits[1].0));
        let (_, text) = render(&mut panel, &cx, 44, 40);
        let footer_text = text
            .lines()
            .skip(usize::from(footer.y))
            .collect::<Vec<_>>()
            .join("\n");
        assert!(footer_text.contains("CSV Viewer"), "hover previews a row");
        assert!(footer_text.contains("Tabular view"), "hovered description");
    }

    #[test]
    fn short_sidebars_do_not_lose_list_space_to_details() {
        let mut panel = ExtensionsPanel::new();
        panel.set_items(items());
        let (_, text) = render(&mut panel, &ViewCx::default(), 44, 16);
        assert!(!text.contains("BUILT-IN EXTENSION"));
        assert!(text.contains("PDF Viewer"));
        assert!(text.contains("CSV Viewer"));
        assert!(text.contains("Vim"));
    }

    #[test]
    fn selection_navigation_clamps_and_survives_rebuild() {
        let mut panel = ExtensionsPanel::new();
        panel.set_items(items());
        panel.move_up();
        assert_eq!(panel.selected_id(), Some("pdf"), "clamped at first item");
        panel.move_down();
        panel.move_down();
        assert_eq!(panel.selected_id(), Some("vim"));
        panel.move_down();
        assert_eq!(panel.selected_id(), Some("vim"), "clamped at last item");

        panel.select(1); // "csv"
        let mut next = items();
        next[1].enabled = true; // a toggle rebuilds the list
        panel.set_items(next);
        assert_eq!(
            panel.selected_id(),
            Some("csv"),
            "selection survives rebuild by id"
        );
    }
}
