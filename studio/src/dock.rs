//! The window as panes: each part of the program is a pane that can be dragged to another edge, laid over another one as a
//! tab, pulled out into a window of its own or closed. Five arrangements are ready-made, the user's own are kept by name, and
//! the last one is found again at the next start (a file beside the program).

use crate::*;
use egui_dock::{DockArea, DockState, NodeIndex, TabViewer};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, PartialEq, Eq, Debug, Serialize, Deserialize)]
pub enum Pane {
    Game,
    Graph,
    Blocks,
    Steps,
    World,
    Object,
    Map,
    Props,
    Log,
    Strip,
    Timeline,
    State,
    Sounds, // (new panes go last: an arrangement that was saved knows the panes by these names, the window by their order)
}

pub const ALL: [Pane; 13] = [Pane::Game, Pane::Graph, Pane::World, Pane::Object, Pane::Steps, Pane::Props, Pane::Blocks, Pane::Sounds, Pane::Strip, Pane::Timeline, Pane::Map, Pane::State, Pane::Log];

impl Pane {
    pub fn name(self, english: bool) -> &'static str {
        let (uk, en) = match self {
            Pane::Game => ("Гра", "Game"),
            Pane::Graph => ("Граф квесту", "Quest graph"),
            Pane::Blocks => ("Блоки", "Blocks"),
            Pane::Steps => ("Кроки квесту", "Quest steps"),
            Pane::World => ("Світ", "World"),
            Pane::Object => ("Об'єкт", "Object"),
            Pane::Map => ("Мапа", "Map"),
            Pane::Props => ("Властивості", "Properties"),
            Pane::Log => ("Журнал", "Log"),
            Pane::Strip => ("Стрічка кроків", "Step strip"),
            Pane::Timeline => ("Монтаж заставки", "Scene timeline"),
            Pane::State => ("Стан гри", "Game state"),
            Pane::Sounds => ("Звуки", "Sounds"),
        };
        if english {
            en
        } else {
            uk
        }
    }
}

/// The ready-made arrangements, as shown to the user before they were built.
pub const PRESETS: [(&str, &str); 5] = [("Класичний", "Classic"), ("Кадр на весь екран", "Full picture"), ("Квест", "Quest"), ("Монтаж", "Editing"), ("Налагодження", "Debugging")];

/// The fraction of a split is the share of the left or the upper part, whichever of the two is the new one.
pub fn preset(n: usize, screen: Rect) -> DockState<Pane> {
    let root = NodeIndex::root();
    match n {
        // the picture in the whole window, the rest floats over it
        1 => {
            let mut d = DockState::new(vec![Pane::Game]);
            d.main_surface_mut().split_below(root, 0.86, vec![Pane::Strip]);
            let world = d.add_window(vec![Pane::World]);
            if let Some(w) = d.get_window_state_mut(world) {
                w.set_position(screen.left_top() + vec2(16.0, 130.0)).set_size(vec2(250.0, 360.0));
            }
            let object = d.add_window(vec![Pane::Object, Pane::Props]);
            if let Some(w) = d.get_window_state_mut(object) {
                w.set_position(pos2(screen.right() - 376.0, screen.top() + 130.0)).set_size(vec2(360.0, 300.0));
            }
            d
        }
        // the graph beside the picture
        2 => {
            let mut d = DockState::new(vec![Pane::Graph]);
            let t = d.main_surface_mut();
            let [graph, game] = t.split_right(root, 0.56, vec![Pane::Game]);
            t.split_below(game, 0.5, vec![Pane::Props, Pane::Object]);
            let [graph, _] = t.split_left(graph, 0.24, vec![Pane::Blocks, Pane::Steps]);
            t.split_below(graph, 0.78, vec![Pane::Log]);
            d
        }
        // a scene: the picture above, its shots along the time below
        3 => {
            let mut d = DockState::new(vec![Pane::Game]);
            let t = d.main_surface_mut();
            let [game, _] = t.split_below(root, 0.6, vec![Pane::Timeline, Pane::Sounds, Pane::Log]);
            let [game, _] = t.split_left(game, 0.18, vec![Pane::Steps, Pane::Blocks]);
            t.split_right(game, 0.7, vec![Pane::Props, Pane::Object]);
            d
        }
        // the log and the game's state large, the picture beside them
        4 => {
            let mut d = DockState::new(vec![Pane::Log, Pane::Graph]);
            let t = d.main_surface_mut();
            let [log, game] = t.split_right(root, 0.55, vec![Pane::Game]);
            t.split_below(game, 0.52, vec![Pane::State, Pane::Object]);
            t.split_left(log, 0.28, vec![Pane::Steps, Pane::World]);
            d
        }
        // the world at the left, the picture in the middle, the properties at the right
        _ => {
            let mut d = DockState::new(vec![Pane::Game, Pane::Graph]);
            let t = d.main_surface_mut();
            let [centre, _] = t.split_left(root, 0.17, vec![Pane::World, Pane::Steps]);
            let [centre, right] = t.split_right(centre, 0.72, vec![Pane::Props]);
            t.split_below(centre, 0.76, vec![Pane::Blocks, Pane::Sounds, Pane::Log]);
            t.split_above(right, 0.34, vec![Pane::Object, Pane::Map]);
            d
        }
    }
}

#[derive(Serialize, Deserialize)]
struct Kept {
    current: String,
    dock: DockState<Pane>,
    own: Vec<(String, DockState<Pane>)>,
}

pub struct Layout {
    dock: DockState<Pane>,
    /// The name shown in the bar: a ready-made arrangement's or the user's own.
    current: String,
    own: Vec<(String, DockState<Pane>)>,
    /// A ready-made arrangement to lay out as soon as the window's size is known.
    want: Option<usize>,
    /// A pane to bring to the front at the next frame.
    front: Option<Pane>,
    /// The name being typed for the arrangement to keep.
    naming: String,
    written: String,
    looked: Instant,
    /// The shot chosen in the scene's timeline.
    pub shot: usize,
    silent: bool,
}

/// A place the library has not laid out yet is "nowhere": infinite numbers, which JSON writes as null and then cannot read
/// back as a number. Such a place is found again at the first frame anyway, so a null under "x" or "y" becomes 0.
fn finite(value: &mut serde_json::Value) {
    match value {
        serde_json::Value::Object(map) => {
            for (key, v) in map.iter_mut() {
                if v.is_null() && (key == "x" || key == "y") {
                    *v = serde_json::Value::from(0.0);
                } else {
                    finite(v);
                }
            }
        }
        serde_json::Value::Array(list) => list.iter_mut().for_each(finite),
        _ => {}
    }
}

/// An arrangement read from a file is looked over before the library sees it: the splits are kept inside the window, the
/// front tab is one that exists. One with a pane named twice or with far too many windows is refused.
fn sound(mut dock: DockState<Pane>) -> Option<DockState<Pane>> {
    if dock.surfaces_count() > 13 {
        return None;
    }
    let panes: Vec<Pane> = dock.iter_all_tabs().map(|(_, pane)| *pane).collect();
    if panes.iter().enumerate().any(|(i, pane)| panes[..i].contains(pane)) {
        return None; // a pane twice: two parts of the window would answer to one name
    }
    for (_, node) in dock.iter_all_nodes_mut() {
        match node {
            egui_dock::Node::Vertical { fraction, .. } | egui_dock::Node::Horizontal { fraction, .. } => *fraction = if fraction.is_finite() { fraction.clamp(0.05, 0.95) } else { 0.5 },
            egui_dock::Node::Leaf { tabs, active, scroll, .. } => {
                if active.0 >= tabs.len() {
                    *active = egui_dock::TabIndex(0);
                }
                if !scroll.is_finite() {
                    *scroll = 0.0;
                }
            }
            egui_dock::Node::Empty => {}
        }
    }
    Some(dock)
}

impl Kept {
    fn to_text(&self) -> Option<String> {
        let mut value = serde_json::to_value(self).ok()?;
        finite(&mut value);
        serde_json::to_string(&value).ok()
    }

    fn from_text(text: &str) -> Option<Kept> {
        let mut value: serde_json::Value = serde_json::from_str(text).ok()?;
        finite(&mut value);
        let mut kept: Kept = serde_json::from_value(value).ok()?;
        kept.dock = sound(kept.dock)?;
        kept.own = kept.own.into_iter().take(16).filter_map(|(name, dock)| Some((name.chars().take(32).collect(), sound(dock)?))).collect();
        kept.current = kept.current.chars().take(32).collect();
        Some(kept)
    }
}

fn file() -> Option<PathBuf> {
    Some(std::env::current_exe().ok()?.parent()?.join("DPQuestStudio.layout.json"))
}

impl Layout {
    /// The arrangement of the last time; without one, the picture first when the game started the program, else the graph.
    pub fn load(from_game: bool) -> Layout {
        let kept = file().and_then(|f| std::fs::read_to_string(f).ok()).and_then(|text| Kept::from_text(&text).map(|k| (k, text)));
        let fresh = kept.is_none();
        let (kept, written) = kept.unwrap_or_else(|| (Kept { current: String::new(), dock: DockState::new(Vec::new()), own: Vec::new() }, String::new()));
        Layout {
            dock: kept.dock,
            current: kept.current,
            own: kept.own,
            want: fresh.then_some(if from_game { 0 } else { 2 }),
            front: None,
            naming: String::new(),
            written,
            looked: Instant::now(),
            shot: 0,
            silent: false,
        }
    }

    /// Lays out a ready-made arrangement at the next frame.
    pub fn choose(&mut self, n: usize) {
        self.want = Some(n.min(PRESETS.len() - 1));
    }

    /// Nothing is written beside the program from now on.
    pub fn quiet(&mut self) {
        self.silent = true;
    }

    pub fn has(&self, pane: Pane) -> bool {
        self.dock.find_tab(&pane).is_some()
    }

    /// Shows the pane: in front of its neighbours, or opened when it was closed.
    pub fn bring(&mut self, pane: Pane) {
        self.front = Some(pane);
    }

    fn bring_now(&mut self, pane: Pane) {
        match self.dock.find_tab(&pane) {
            Some(place) => self.dock.set_active_tab(place),
            None => self.dock.push_to_focused_leaf(pane),
        }
    }

    fn toggle(&mut self, pane: Pane) {
        match self.dock.find_tab(&pane) {
            Some(place) => {
                self.dock.remove_tab(place);
            }
            None => self.dock.push_to_focused_leaf(pane),
        }
    }

    /// Writes the arrangement beside the program when it has changed; looked at once a second.
    fn keep(&mut self) {
        if self.silent || self.looked.elapsed() < Duration::from_secs(1) {
            return;
        }
        self.looked = Instant::now();
        let kept = Kept { current: self.current.clone(), dock: self.dock.clone(), own: self.own.clone() };
        let Some(text) = kept.to_text() else { return };
        if text != self.written {
            if let Some(f) = file() {
                let _ = std::fs::write(f, &text);
            }
            self.written = text;
        }
    }
}

struct Viewer<'a> {
    studio: &'a mut Studio,
}

impl TabViewer for Viewer<'_> {
    type Tab = Pane;

    fn title(&mut self, tab: &mut Pane) -> egui::WidgetText {
        RichText::new(tab.name(self.studio.english)).font(bold(13.5)).into()
    }

    fn id(&mut self, tab: &mut Pane) -> egui::Id {
        egui::Id::new(("pane", *tab as u8)) // not the title: that changes with the language
    }

    fn ui(&mut self, ui: &mut egui::Ui, tab: &mut Pane) {
        let s = &mut *self.studio;
        match *tab {
            Pane::Game => s.game_pane(ui),
            Pane::Graph => s.graph_pane(ui),
            pane => {
                egui::Frame::new().inner_margin(egui::Margin::symmetric(12, 10)).show(ui, |ui| match pane {
                    Pane::Blocks => s.blocks_pane(ui),
                    Pane::Steps => s.steps_pane(ui),
                    Pane::World => s.world_pane(ui),
                    Pane::Object => s.object_pane(ui),
                    Pane::Map => s.map(ui),
                    Pane::Props => s.props_pane(ui),
                    Pane::Log => s.log_pane(ui),
                    Pane::Strip => s.strip_pane(ui),
                    Pane::Timeline => s.timeline_pane(ui),
                    Pane::Sounds => s.sounds_pane(ui),
                    _ => s.state_pane(ui),
                });
            }
        }
    }

    fn scroll_bars(&self, _tab: &Pane) -> [bool; 2] {
        [false, false] // every pane scrolls what it needs itself
    }
}

fn dock_style(ui: &egui::Ui) -> egui_dock::Style {
    let mut s = egui_dock::Style::from_egui(ui.style().as_ref());
    s.dock_area_padding = None;
    s.main_surface_border_stroke = Stroke::NONE;
    s.separator.width = 3.0;
    s.separator.color_idle = BG;
    s.separator.color_hovered = LINE;
    s.separator.color_dragged = LIGHT;
    s.tab_bar.bg_fill = BG;
    s.tab_bar.height = 30.0;
    s.tab_bar.corner_radius = CornerRadius::ZERO;
    s.tab_bar.hline_color = HAIR;
    s.tab_bar.fill_tab_bar = false;
    let look = |fill: Color32, text: Color32| egui_dock::TabInteractionStyle { outline_color: Color32::TRANSPARENT, corner_radius: CornerRadius::ZERO, bg_fill: fill, text_color: text };
    s.tab.active = look(PANEL, TEXT);
    s.tab.inactive = look(BG, FAINT);
    s.tab.focused = look(PANEL, Color32::WHITE);
    s.tab.hovered = look(RAISED, Color32::WHITE);
    s.tab.active_with_kb_focus = look(PANEL, TEXT);
    s.tab.inactive_with_kb_focus = look(BG, FAINT);
    s.tab.focused_with_kb_focus = look(PANEL, Color32::WHITE);
    s.tab.tab_body.inner_margin = egui::Margin::ZERO;
    s.tab.tab_body.stroke = Stroke::NONE;
    s.tab.tab_body.corner_radius = CornerRadius::ZERO;
    s.tab.tab_body.bg_fill = PANEL;
    s.tab.hline_below_active_tab_name = false;
    s.buttons.close_tab_color = FAINT;
    s.buttons.close_tab_active_color = Color32::WHITE;
    s.buttons.close_tab_bg_fill = HOVER;
    s.overlay.selection_color = Color32::from_rgba_unmultiplied(0xF4, 0xF4, 0xF2, 40);
    s.overlay.button_color = LINE;
    s.overlay.button_border_stroke = Stroke::new(1.0_f32, LIGHT);
    s
}

impl Studio {
    pub fn kind_word(&self, kind: Kind) -> &'static str {
        match kind {
            Kind::Talk => self.t("розмова", "talk"),
            Kind::Line => self.t("репліка", "line"),
            Kind::Reach => self.t("зона", "zone"),
            Kind::Wait => self.t("година", "hour"),
            Kind::Fish => self.t("риба", "fish"),
            Kind::Darts => self.t("дартс", "darts"),
            Kind::HaveItem => self.t("предмет", "item"),
            Kind::HaveMoney => self.t("гроші", "money"),
            Kind::Drive => self.t("машина", "car"),
            Kind::Defeat => self.t("вороги", "enemies"),
            Kind::Scene => self.t("заставка", "scene"),
        }
    }

    /// Everything under the bar: the panes where the user has put them.
    pub fn panes(&mut self, ctx: &egui::Context) {
        if let Some(n) = self.layout.want.take() {
            self.layout.dock = preset(n, ctx.screen_rect());
            self.layout.current = PRESETS[n].0.to_string();
        }
        if let Some(pane) = self.layout.front.take() {
            self.layout.bring_now(pane);
        }
        let (close, eject) = (self.t("Закрити панель", "Close the pane").to_string(), self.t("В окреме вікно", "Into a window of its own").to_string());
        let words = &mut self.layout.dock.translations.tab_context_menu;
        (words.close_button, words.eject_button) = (close, eject);
        // the panes draw with the whole program in their hands, so the arrangement is taken out for the while
        let mut dock = std::mem::replace(&mut self.layout.dock, DockState::new(Vec::new()));
        egui::CentralPanel::default().frame(egui::Frame::new().fill(BG)).show(ctx, |ui| {
            if dock.iter_all_tabs().next().is_none() {
                ui.centered_and_justified(|ui| {
                    ui.label(RichText::new(self.t("Усі панелі закрито. Відкрийте потрібні в меню «Вікно» або виберіть там готову розкладку.", "All panes are closed. Open the ones you need in the menu \"Window\" or choose a ready-made arrangement there.")).color(FAINT));
                });
                return;
            }
            let style = dock_style(ui);
            DockArea::new(&mut dock).style(style).show_close_buttons(false).show_leaf_collapse_buttons(false).show_leaf_close_all_buttons(false).show_inside(ui, &mut Viewer { studio: self });
        });
        self.layout.dock = dock;
        self.layout.keep();
    }

    /// The arrangements: the ready-made ones, the user's own, keeping the present one.
    fn arrangements(&mut self, ui: &mut egui::Ui) {
        ui.label(RichText::new(self.t("Готові розкладки", "Ready-made arrangements")).color(FAINT).size(12.5));
        for (n, (uk, en)) in PRESETS.iter().enumerate() {
            let chosen = self.layout.current == *uk;
            if ui.selectable_label(chosen, self.t(uk, en)).clicked() {
                self.layout.choose(n);
                ui.close_menu();
            }
        }
        if !self.layout.own.is_empty() {
            ui.separator();
            ui.label(RichText::new(self.t("Ваші розкладки", "Your arrangements")).color(FAINT).size(12.5));
            let mut gone = None;
            let mut taken = None;
            for (i, (name, _)) in self.layout.own.iter().enumerate() {
                ui.horizontal(|ui| {
                    if ui.selectable_label(self.layout.current == *name, name).clicked() {
                        taken = Some(i);
                    }
                    if ui.small_button("✕").on_hover_text(self.t("Забути цю розкладку", "Forget this arrangement")).clicked() {
                        gone = Some(i);
                    }
                });
            }
            if let Some(i) = taken {
                self.layout.dock = self.layout.own[i].1.clone();
                self.layout.current = self.layout.own[i].0.clone();
                ui.close_menu();
            }
            if let Some(i) = gone {
                self.layout.own.remove(i);
            }
        }
        ui.separator();
        ui.label(RichText::new(self.t("Зберегти теперішню як", "Keep the present one as")).color(FAINT).size(12.5));
        ui.horizontal(|ui| {
            let hint = self.t("назва", "name").to_string();
            ui.add(egui::TextEdit::singleline(&mut self.layout.naming).hint_text(hint).desired_width(150.0).char_limit(32));
            let name = self.layout.naming.trim().to_string();
            let free = !name.is_empty() && !PRESETS.iter().any(|p| p.0 == name || p.1 == name) && (self.layout.own.len() < 16 || self.layout.own.iter().any(|o| o.0 == name));
            if ui.add_enabled(free, egui::Button::new(self.t("Зберегти", "Keep"))).clicked() {
                let dock = self.layout.dock.clone();
                match self.layout.own.iter_mut().find(|o| o.0 == name) {
                    Some(o) => o.1 = dock,
                    None => self.layout.own.push((name.clone(), dock)),
                }
                self.layout.current = name;
                self.layout.naming.clear();
                ui.close_menu();
            }
        });
    }

    /// The menu "Window": the arrangements and which panes are open.
    pub fn window_menu(&mut self, ui: &mut egui::Ui) {
        self.arrangements(ui);
        ui.separator();
        ui.label(RichText::new(self.t("Панелі", "Panes")).color(FAINT).size(12.5));
        for pane in ALL {
            let mut open = self.layout.has(pane);
            if ui.checkbox(&mut open, pane.name(self.english)).clicked() {
                self.layout.toggle(pane);
            }
        }
        ui.separator();
        ui.label(RichText::new(self.t("Панель тягніть за її назву: до краю, на іншу панель або геть із вікна. Правий клік по назві закриває її або виносить в окреме вікно.", "Drag a pane by its name: to an edge, onto another pane or out of the window. A right click on the name closes it or puts it into a window of its own.")).color(FAINT).size(12.5));
    }

    /// The name of the present arrangement, for the bar; a click opens the list.
    pub fn arrangement_button(&mut self, ui: &mut egui::Ui) {
        let name = match PRESETS.iter().find(|p| p.0 == self.layout.current) {
            Some((uk, en)) => self.t(uk, en).to_string(),
            None if self.layout.current.is_empty() => self.t("своя", "own").to_string(),
            None => self.layout.current.clone(),
        };
        ui.menu_button(format!("{}: {name}", self.t("Розкладка", "Arrangement")), |ui| self.arrangements(ui)).response.on_hover_text(self.t("Готові розкладки вікна й ваші власні.", "The window's ready-made arrangements and your own."));
    }

    // ---- the strip of steps ---------------------------------------------------------------------------------

    /// The quest's steps as a row of cards, in their order.
    pub fn strip_pane(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::horizontal().show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 8.0;
                let tall = ui.available_height().clamp(64.0, 92.0);
                for i in 0..self.quest.steps.len() {
                    let step = &self.quest.steps[i];
                    let chosen = self.selected == Some(i);
                    let (rect, response) = ui.allocate_exact_size(vec2(200.0, tall), Sense::click());
                    let fill = if chosen { LIGHT } else if response.hovered() { HOVER } else { RAISED };
                    let (ink, quiet) = if chosen { (INK, INK_MUTED) } else { (TEXT, FAINT) };
                    let p = ui.painter().with_clip_rect(rect);
                    p.rect_filled(rect, 0.0, fill);
                    p.text(rect.left_top() + vec2(12.0, 8.0), egui::Align2::LEFT_TOP, (i + 1).to_string(), title(22.0), ink);
                    p.text(rect.right_top() + vec2(-12.0, 12.0), egui::Align2::RIGHT_TOP, self.kind_word(step.kind), FontId::proportional(12.5), quiet);
                    let name = if step.title.trim().is_empty() { self.kind_word(step.kind).to_string() } else { step.title.trim().to_string() };
                    let galley = p.layout_no_wrap(name, bold(14.0), ink);
                    p.with_clip_rect(rect.shrink2(vec2(12.0, 0.0))).galley(pos2(rect.left() + 12.0, rect.bottom() - 10.0 - galley.size().y), galley, ink);
                    if response.clicked() {
                        self.selected = Some(i);
                    }
                }
                let (rect, response) = ui.allocate_exact_size(vec2(92.0, tall), Sense::click());
                ui.painter().rect_stroke(rect.shrink(0.5), 0.0, Stroke::new(1.0_f32, if response.hovered() { LIGHT } else { LINE }), egui::StrokeKind::Inside);
                ui.painter().text(rect.center(), egui::Align2::CENTER_CENTER, self.t("+ крок", "+ step"), FontId::proportional(13.0), if response.hovered() { TEXT } else { FAINT });
                if response.on_hover_text(self.t("Відкриває панель «Блоки»: клік по блоку додає крок.", "Opens the pane \"Blocks\": a click on a block adds a step.")).clicked() {
                    self.layout.bring(Pane::Blocks);
                }
            });
        });
    }

    // ---- the timeline of a scene ----------------------------------------------------------------------------

    /// The shots of the chosen scene along the time: the camera, who moves, what is said. The right edge of a shot is dragged
    /// to make it longer or shorter.
    pub fn timeline_pane(&mut self, ui: &mut egui::Ui) {
        let english = self.english;
        let t = |uk: &'static str, en: &'static str| if english { en } else { uk };
        let Some(index) = self.selected.filter(|&i| self.quest.steps.get(i).is_some_and(|s| s.kind == Kind::Scene)) else {
            ui.label(RichText::new(t("Виберіть крок «Заставка»: тут з'являться її кадри вздовж часу.", "Choose a step \"A scene\": its shots appear here along the time.")).color(FAINT));
            return;
        };
        let step = &mut self.quest.steps[index];
        if step.shots.is_empty() {
            ui.label(RichText::new(t("У заставці ще немає кадрів. Додайте перший у панелі «Властивості»: камера береться з гри.", "The scene has no shots yet. Add the first one in the pane \"Properties\": the camera is taken from the game.")).color(FAINT));
            return;
        }
        let chosen = self.layout.shot.min(step.shots.len() - 1);
        self.layout.shot = chosen;
        const NAMES: f32 = 96.0;
        const ROW: f32 = 34.0;
        let total: i32 = step.shots.iter().map(|h| h.glide.max(0) + h.hold.max(0)).sum();
        let width = (ui.available_width() - NAMES - 4.0).max(200.0);
        let per_tenth = width / (total.max(40) as f32 * 1.08); // a little room after the last shot
        let (area, _) = ui.allocate_exact_size(vec2(NAMES + width, 24.0 + ROW * 3.0), Sense::hover());
        let p = ui.painter_at(area);
        let x0 = area.left() + NAMES;
        // the ruler: a tick a second
        let every = if per_tenth * 10.0 < 28.0 { 5 } else { 1 };
        let mut second = 0;
        while (second * 10) as f32 * per_tenth < width {
            let x = x0 + (second * 10) as f32 * per_tenth;
            p.line_segment([pos2(x, area.top() + 14.0), pos2(x, area.bottom())], Stroke::new(1.0_f32, HAIR));
            p.text(pos2(x + 4.0, area.top()), egui::Align2::LEFT_TOP, format!("{second} {}", t("с", "s")), FontId::proportional(12.0), FAINT);
            second += every;
        }
        for (row, name) in [t("Камера", "Camera"), t("Рух", "Motion"), t("Репліки", "Lines")].into_iter().enumerate() {
            let y = area.top() + 24.0 + ROW * row as f32;
            p.text(pos2(area.left(), y + ROW / 2.0), egui::Align2::LEFT_CENTER, name, bold(13.5), TEXT);
            p.line_segment([pos2(area.left(), y + ROW), pos2(area.right(), y + ROW)], Stroke::new(1.0_f32, HAIR));
        }
        let mut start = 0;
        let mut pick = None;
        let mut edges = Vec::new();
        for (k, shot) in step.shots.iter().enumerate() {
            let (glide, hold) = (shot.glide.max(0), shot.hold.max(0));
            let left = x0 + start as f32 * per_tenth;
            let right = x0 + (start + glide + hold) as f32 * per_tenth;
            start += glide + hold;
            let on = k == chosen;
            let (fill, ink) = if on { (LIGHT, INK) } else { (BUTTON, TEXT) };
            let clip = |row: usize| Rect::from_min_max(pos2(left + 1.0, area.top() + 24.0 + ROW * row as f32 + 4.0), pos2((right - 1.0).max(left + 3.0), area.top() + 24.0 + ROW * (row + 1) as f32 - 4.0));
            let words = |rect: Rect, text: String| {
                let galley = p.layout_no_wrap(text, FontId::proportional(13.0), ink);
                p.with_clip_rect(rect.shrink2(vec2(6.0, 0.0))).galley(pos2(rect.left() + 8.0, rect.center().y - galley.size().y / 2.0), galley, ink);
            };
            // the camera: the part it travels in is drawn quieter than the part it holds
            let camera = clip(0);
            p.rect_filled(camera, 0.0, fill);
            if glide > 0 {
                let travel = Rect::from_min_max(camera.min, pos2((left + glide as f32 * per_tenth).min(camera.right()), camera.bottom()));
                p.rect_filled(travel, 0.0, if on { Color32::from_rgb(0xC2, 0xC2, 0xC6) } else { LINE });
            }
            words(camera, format!("{} {}", t("Кадр", "Shot"), k + 1));
            if shot.who != 0 {
                let r = clip(1);
                p.rect_filled(r, 0.0, fill);
                words(r, format!("{} · {}/{}", if shot.who == 1 { t("Йорк", "York") } else { t("персонаж", "character") }, shot.motion_set, shot.motion));
            }
            if !shot.line.trim().is_empty() {
                let r = clip(2);
                p.rect_filled(r, 0.0, fill);
                words(r, shot.line.trim().to_string());
            }
            // the whole column chooses the shot; its right edge changes how long it holds
            let column = Rect::from_min_max(pos2(left, area.top() + 24.0), pos2(right.max(left + 3.0), area.bottom()));
            if ui.interact(column, ui.id().with(("shot", k)), Sense::click()).clicked() {
                pick = Some(k);
            }
            edges.push((k, left, right, glide, camera));
        }
        // the edges last, so that they lie over the columns beside them
        for (k, left, right, glide, camera) in edges {
            let edge = Rect::from_min_max(pos2(right - 5.0, camera.top()), pos2(right + 5.0, camera.bottom()));
            let handle = ui.interact(edge, ui.id().with(("edge", k)), Sense::drag()).on_hover_cursor(egui::CursorIcon::ResizeHorizontal);
            if handle.dragged() {
                ui.ctx().set_cursor_icon(egui::CursorIcon::ResizeHorizontal);
                let pointer = handle.interact_pointer_pos().map(|at| at.x).unwrap_or(right);
                let wanted = ((pointer - left) / per_tenth).round() as i32 - glide;
                step.shots[k].hold = wanted.clamp(1, 600);
                pick = Some(k);
            }
        }
        if let Some(k) = pick {
            self.layout.shot = k;
        }
        ui.add_space(6.0);
        let count = step.shots.len();
        let shot = &mut step.shots[self.layout.shot];
        let seconds = |ui: &mut egui::Ui, tenths: &mut i32| {
            let mut v = *tenths as f32 / 10.0;
            if ui.add_sized([70.0, 24.0], egui::DragValue::new(&mut v).speed(0.1).range(0.0..=60.0).suffix(if english { " s" } else { " с" })).changed() {
                *tenths = (v * 10.0).round() as i32;
            }
        };
        ui.horizontal_wrapped(|ui| {
            ui.label(RichText::new(format!("{} {} {} {count}", t("Кадр", "Shot"), self.layout.shot + 1, t("із", "of"))).font(bold(14.0)));
            ui.add_space(8.0);
            if self.layout.shot > 0 {
                ui.label(RichText::new(t("Камера їде", "Camera comes in")).color(MUTED));
                seconds(ui, &mut shot.glide);
            }
            ui.label(RichText::new(t("Тримати", "Hold")).color(MUTED));
            seconds(ui, &mut shot.hold);
            ui.label(RichText::new(t("Репліка", "Line")).color(MUTED));
            ui.add(egui::TextEdit::singleline(&mut shot.line).desired_width(ui.available_width().clamp(160.0, 520.0)).char_limit(159));
        });
        ui.label(RichText::new(format!("{}: {:.1} {}. {}", t("Уся заставка", "The whole scene"), total as f32 / 10.0, t("с", "s"), t("Камеру, рух і нові кадри задає панель «Властивості».", "The camera, the motion and new shots are set in the pane \"Properties\"."))).color(FAINT).size(12.5));
    }

    // ---- the game's state -------------------------------------------------------------------------------------

    /// What the game says about itself now.
    pub fn state_pane(&mut self, ui: &mut egui::Ui) {
        let english = self.english;
        let t = |uk: &'static str, en: &'static str| if english { en } else { uk };
        let line = |ui: &mut egui::Ui, name: &str, value: String| {
            Self::prop(ui, name, |ui| {
                ui.label(RichText::new(value).color(TEXT));
            });
        };
        let Some(g) = &self.game else {
            ui.label(RichText::new(t("Гру не знайдено. Запустіть гру з модом і відкрийте Студію з меню F10.", "No game found. Start the game with the mod and open the Studio from the F10 menu.")).color(FAINT));
            return;
        };
        egui::ScrollArea::vertical().show(ui, |ui| {
            line(ui, "UltimateFIXDP", g.version.clone());
            line(ui, t("Гра", "Game"), if g.in_game { t("у світі", "in the world") } else { t("у меню", "in a menu") }.to_string());
            if g.in_game {
                line(ui, t("Йорк", "York"), format!("{:.1}   {:.1}   {:.1}", g.x, g.y, g.z));
                line(ui, t("Напрям", "Heading"), format!("{:.0}°", g.yaw.to_degrees()));
                line(ui, t("Зона", "Zone"), g.zone.to_string());
                line(ui, t("Час у грі", "Time in the game"), format!("{:02}:{:02}", g.hour, g.minute));
                line(ui, t("Камера", "Camera"), if g.free { t("вільна", "free") } else { t("гри", "the game's") }.to_string());
            }
            line(ui, t("Квест", "Quest"), if g.running { format!("{} {} {} {}", t("крок", "step"), g.step, t("із", "of"), g.steps) } else { t("не запущено", "not running").to_string() });
            if !g.state.trim().is_empty() {
                line(ui, t("Стан кроку", "Step state"), g.state.clone());
            }
            if let Some((size, rate, objects)) = self.world.summary() {
                line(ui, t("Кадр", "Picture"), format!("{:.0} × {:.0} · {rate} {}", size.x, size.y, t("кадр/с", "fps")));
                line(ui, t("Об'єктів поруч", "Objects near"), objects.to_string());
            }
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn panes_of(d: &DockState<Pane>) -> Vec<Pane> {
        d.iter_all_tabs().map(|(_, pane)| *pane).collect()
    }

    #[test]
    fn presets_hold_each_pane_once() {
        let screen = Rect::from_min_size(Pos2::ZERO, vec2(1280.0, 800.0));
        for n in 0..PRESETS.len() {
            let panes = panes_of(&preset(n, screen));
            assert!(panes.contains(&Pane::Game), "arrangement {n} has no picture");
            assert!(panes.len() >= 4, "arrangement {n} is nearly empty");
            for pane in ALL {
                assert!(panes.iter().filter(|p| **p == pane).count() <= 1, "arrangement {n} holds {pane:?} twice");
            }
        }
    }

    #[test]
    fn every_pane_is_listed_and_named() {
        for pane in [Pane::Game, Pane::Graph, Pane::Blocks, Pane::Steps, Pane::World, Pane::Object, Pane::Map, Pane::Props, Pane::Log, Pane::Strip, Pane::Timeline, Pane::State, Pane::Sounds] {
            assert!(ALL.contains(&pane), "{pane:?} cannot be opened from the menu");
            assert!(!pane.name(false).is_empty() && !pane.name(true).is_empty());
        }
    }

    #[test]
    fn arrangement_round_trip() {
        let screen = Rect::from_min_size(Pos2::ZERO, vec2(1920.0, 1080.0));
        let kept = Kept { current: "моя".into(), dock: preset(1, screen), own: vec![("друга".into(), preset(3, screen))] };
        // arrangements never shown yet: their places are still "nowhere", the hardest case for the file
        let text = kept.to_text().unwrap();
        let back = Kept::from_text(&text).unwrap();
        assert_eq!(back.current, "моя");
        assert_eq!(panes_of(&back.dock), panes_of(&kept.dock));
        assert_eq!(back.own.len(), 1);
        assert_eq!(panes_of(&back.own[0].1), panes_of(&kept.own[0].1));
        // a file that is not an arrangement is refused, and the program starts with a ready-made one
        assert!(Kept::from_text("{\"current\":1}").is_none());
        assert!(Kept::from_text("not json").is_none());
        // a file changed by hand: a split outside the window is put right, a pane named twice is refused
        let spoiled = text.replacen("\"fraction\":0.86", "\"fraction\":7.5", 1);
        assert_ne!(spoiled, text);
        let mut mended = Kept::from_text(&spoiled).unwrap();
        let splits: Vec<f32> = mended.dock.iter_all_nodes_mut().filter_map(|(_, node)| match node {
            egui_dock::Node::Vertical { fraction, .. } | egui_dock::Node::Horizontal { fraction, .. } => Some(*fraction),
            _ => None,
        }).collect();
        assert_eq!(splits, vec![0.95]);
        let twice = text.replacen("\"Strip\"", "\"Game\"", 1);
        assert_ne!(twice, text);
        assert!(Kept::from_text(&twice).is_none());
    }
}
