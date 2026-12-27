//! DPQuest Studio: a quest editor for UltimateFIXDP. The window is made of panes the user arranges (dock.rs): the game's
//! picture, the quest's graph, the world's objects, a step's properties, the map, the log and more.
//! Opens and saves `.dpquest`; "Run in the game" sends the quest to the mod and starts it.
//! The look is that of the mod's F10 menu: its colours, its letters, square rows, white for what is chosen.
#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

mod dock;
mod game;
mod game_view;
mod model;
mod plan;
mod view;

use eframe::egui::{self, pos2, vec2, Color32, CornerRadius, FontId, Pos2, Rect, RichText, Sense, Stroke, Vec2};
use game::{Answer, GameState, Lists, Request};
use model::{Kind, Place, Quest, Shot, Step, MAX_STEPS};
use std::path::PathBuf;
use std::sync::mpsc::{Receiver, Sender};
use std::time::{Duration, Instant};

// The colours of the mod's panel (src/ui/theme.h).
const BG: Color32 = Color32::from_rgb(0x08, 0x08, 0x0A);
const CANVAS: Color32 = Color32::from_rgb(0x0D, 0x0D, 0x0F);
const PANEL: Color32 = Color32::from_rgb(0x0D, 0x0D, 0x0F);
const RAISED: Color32 = Color32::from_rgb(0x22, 0x22, 0x27);
const HAIR: Color32 = Color32::from_rgb(0x2A, 0x2A, 0x2F);
const BUTTON: Color32 = Color32::from_rgb(0x2A, 0x2A, 0x2F);
const HOVER: Color32 = Color32::from_rgb(0x3A, 0x3A, 0x3F);
const LINE: Color32 = Color32::from_rgb(0x3A, 0x3A, 0x3F);
const FIELD: Color32 = Color32::from_rgb(0x11, 0x11, 0x14);
const LIGHT: Color32 = Color32::from_rgb(0xF4, 0xF4, 0xF2);
const INK: Color32 = Color32::from_rgb(0x0B, 0x0B, 0x0C);
const INK_MUTED: Color32 = Color32::from_rgb(0x4A, 0x4A, 0x50);
const TEXT: Color32 = Color32::from_rgb(0xF4, 0xF4, 0xF2);
const MUTED: Color32 = Color32::from_rgb(0xC2, 0xC2, 0xC6);
const FAINT: Color32 = Color32::from_rgb(0x9C, 0x9C, 0xA2);
const ACCENT: Color32 = Color32::from_rgb(0xC8, 0x20, 0x3A);
const ACCENT_TEXT: Color32 = Color32::from_rgb(0xE5, 0x40, 0x5A);
const CORAL: Color32 = Color32::from_rgb(0xFF, 0x8A, 0x80);
const AMBER: Color32 = Color32::from_rgb(0xF2, 0xB8, 0x4B);

const NODE: Vec2 = vec2(184.0, 84.0);
const STUDIO_SLOT: u32 = 9; // the mod's quest slot this program runs its quest in
const LABEL_W: f32 = 112.0;

struct Studio {
    quest: Quest,
    saved: Quest,
    path: Option<PathBuf>,
    selected: Option<usize>,
    pan: Vec2,
    zoom: f32,
    linking: Option<(usize, bool)>,
    english: bool,
    log: Vec<String>,
    game: Option<GameState>,
    lists: Option<Lists>,
    to_game: Sender<Request>,
    from_game: Receiver<Answer>,
    asked_at: Instant,
    started: Instant,
    waiting: bool,
    screenshot: Option<PathBuf>,
    frames: u32,
    search: String,
    tab: usize,
    help: bool,
    open_begin: bool,
    open_reward: bool,
    // the map
    tiles: Vec<Option<egui::TextureHandle>>,
    tiles_asked: bool,
    map_centre: [f32; 2], // world x, z
    map_scale: f32,       // points per world unit
    map_followed: bool,
    // the floor plan of the building York is in, as the game's own map shows it
    plan: Option<(plan::Plan, egui::TextureHandle)>,
    plan_asked: Option<(i32, i32, i32)>,  // the area, its second field and the floor asked for last
    plan_fitted: Option<(i32, i32, i32)>, // the plan the view was fitted to
    plan_pending: bool,                   // asked for and not answered yet
    map_town: Option<([f32; 2], f32)>,    // the town's view, kept while a building is shown
    layout: dock::Layout,
    world: game_view::GameView,
    map_drag: Option<(usize, u8)>, // a mark being dragged: (step, 0 character / 1 zone / 2 York's arrival)
    // the game's own sounds
    sound_search: String,
    sound_group: usize,              // which group of `model::SOUND_GROUPS` is shown; one more = the music
    sound_pick: Option<(bool, i32)>, // the row chosen last: (music, its number)
    heard_music: bool, // this program put a piece of music on in the game instead of the area's own
    show_pick: bool,   // --pick: a --screenshot shows the list of sounds of the chosen step open
    sound_groups: Vec<usize>,        // the group of every effect of `lists`
}

fn fonts(ctx: &egui::Context) {
    let candidates = [
        "C:\\Windows\\Fonts\\segoeui.ttf",
        "C:\\Windows\\Fonts\\YuGothR.ttc",
        "C:\\Windows\\Fonts\\msyh.ttc",
        "C:\\Windows\\Fonts\\malgun.ttf",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/noto/NotoSans-Regular.ttf",
    ];
    let mut defs = egui::FontDefinitions::default();
    let mut names = Vec::new();
    // the letters of the F10 menu first, the system's behind them for what they do not hold
    let own: [(&str, &'static [u8]); 3] = [
        ("menu", include_bytes!("../../assets/fonts/FiraSans-Medium.ttf")),
        ("bold", include_bytes!("../../assets/fonts/FiraSans-SemiBold.ttf")),
        ("title", include_bytes!("../../assets/fonts/FiraSansExtraCondensed-ExtraBold.ttf")),
    ];
    for (name, bytes) in own {
        defs.font_data.insert(name.into(), std::sync::Arc::new(egui::FontData::from_static(bytes)));
    }
    names.push("menu".to_string());
    for path in candidates {
        if let Ok(bytes) = std::fs::read(path) {
            let name = format!("system{}", names.len());
            defs.font_data.insert(name.clone(), std::sync::Arc::new(egui::FontData::from_owned(bytes)));
            names.push(name);
        }
    }
    for family in [egui::FontFamily::Proportional, egui::FontFamily::Monospace] {
        let list = defs.families.entry(family).or_default();
        for (i, name) in names.iter().enumerate() {
            list.insert(i, name.clone());
        }
    }
    for own in ["bold", "title"] {
        let mut list = vec![own.to_string()];
        list.extend(defs.families[&egui::FontFamily::Proportional].iter().cloned());
        defs.families.insert(egui::FontFamily::Name(own.into()), list);
    }
    ctx.set_fonts(defs);
}

fn bold(size: f32) -> FontId {
    FontId::new(size, egui::FontFamily::Name("bold".into()))
}
fn title(size: f32) -> FontId {
    FontId::new(size, egui::FontFamily::Name("title".into()))
}

fn style(ctx: &egui::Context) {
    let mut v = egui::Visuals::dark();
    v.panel_fill = PANEL;
    v.window_fill = Color32::from_rgb(0x15, 0x15, 0x18);
    v.window_corner_radius = CornerRadius::ZERO;
    v.menu_corner_radius = CornerRadius::ZERO;
    v.window_stroke = Stroke::new(1.0_f32, LINE);
    v.extreme_bg_color = FIELD; // the fields
    v.faint_bg_color = RAISED;
        v.selection.bg_fill = LIGHT;
    v.selection.stroke = Stroke::new(1.0_f32, INK);
    v.text_cursor.stroke = Stroke::new(2.0_f32, LIGHT);
    v.widgets.noninteractive.bg_fill = PANEL;
    v.widgets.noninteractive.bg_stroke = Stroke::new(1.0_f32, HAIR);
    v.widgets.noninteractive.fg_stroke = Stroke::new(1.0_f32, TEXT);
    v.widgets.inactive.bg_fill = LINE; // the box of a checkbox
    v.widgets.inactive.weak_bg_fill = FIELD;
    v.widgets.inactive.bg_stroke = Stroke::new(1.0_f32, LINE);
    v.widgets.inactive.fg_stroke = Stroke::new(1.0_f32, TEXT);
    v.widgets.hovered.bg_fill = HOVER;
    v.widgets.hovered.weak_bg_fill = HOVER;
    v.widgets.hovered.bg_stroke = Stroke::new(1.0_f32, LINE);
    v.widgets.hovered.fg_stroke = Stroke::new(1.0_f32, Color32::WHITE);
    v.widgets.active.bg_fill = HOVER;
    v.widgets.active.weak_bg_fill = HOVER;
    v.widgets.active.bg_stroke = Stroke::new(1.0_f32, LIGHT);
    v.widgets.active.fg_stroke = Stroke::new(1.0_f32, Color32::WHITE);
    v.widgets.open.bg_fill = HOVER;
    v.widgets.open.weak_bg_fill = HOVER;
    for w in [&mut v.widgets.inactive, &mut v.widgets.hovered, &mut v.widgets.active, &mut v.widgets.noninteractive, &mut v.widgets.open] {
        w.corner_radius = CornerRadius::ZERO;
    }
    // always the dark look of the mod, whatever theme the system has
    ctx.set_theme(egui::Theme::Dark);
    ctx.set_visuals_of(egui::Theme::Dark, v.clone());
    ctx.set_visuals_of(egui::Theme::Light, v);
    ctx.style_mut(|s| {
        s.spacing.item_spacing = vec2(6.0, 6.0);
        s.spacing.button_padding = vec2(9.0, 4.0);
        s.spacing.interact_size.y = 26.0;
        for (style, size) in [(egui::TextStyle::Body, 14.0), (egui::TextStyle::Button, 14.0), (egui::TextStyle::Small, 12.5), (egui::TextStyle::Monospace, 13.0)] {
            s.text_styles.insert(style, FontId::proportional(size));
        }
    });
}

fn time_now() -> String {
    let seconds = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    format!("{:02}:{:02}:{:02}", seconds / 3600 % 24, seconds / 60 % 60, seconds % 60) // UTC: the order of the lines is what matters
}

impl Studio {
    fn new(cc: &eframe::CreationContext<'_>, port: u16, open: Option<PathBuf>, screenshot: Option<PathBuf>, english: bool) -> Studio {
        fonts(&cc.egui_ctx);
        style(&cc.egui_ctx);
        let ctx = cc.egui_ctx.clone();
        let (to_game, from_game) = game::start(port, move || ctx.request_repaint());
        let mut studio = Studio {
            quest: Quest::default(),
            saved: Quest::default(),
            path: None,
            selected: Some(0),
            pan: Vec2::ZERO,
            zoom: 1.0,
            linking: None,
            english,
            log: Vec::new(),
            game: None,
            lists: None,
            to_game,
            from_game,
            asked_at: Instant::now() - Duration::from_secs(10),
            started: Instant::now(),
            waiting: false,
            screenshot,
            frames: 0,
            search: String::new(),
            tab: 0,
            help: true,
            open_begin: false,
            open_reward: false,
            tiles: vec![None; 64],
            tiles_asked: false,
            map_centre: [0.0, 0.0],
            map_scale: 0.05,
            map_followed: false,
            plan: None,
            plan_asked: None,
            plan_fitted: None,
            plan_pending: false,
            map_town: None,
            layout: dock::Layout::load(port != 0),
            world: game_view::GameView::new(),
            map_drag: None,
            sound_search: String::new(),
            sound_group: 0,
            sound_pick: None,
            heard_music: false,
            show_pick: false,
            sound_groups: Vec::new(),
        };
        if let Some(path) = open {
            studio.open(path);
        }
        studio
    }

    fn t<'a>(&self, uk: &'a str, en: &'a str) -> &'a str {
        if self.english {
            en
        } else {
            uk
        }
    }

    fn note(&mut self, text: String) {
        self.log.push(format!("{}   {text}", time_now()));
        if self.log.len() > 200 {
            self.log.remove(0);
        }
    }

    fn open(&mut self, path: PathBuf) {
        let ini = path.extension().is_some_and(|e| e.eq_ignore_ascii_case("ini"));
        let result = std::fs::read(&path).map_err(|e| e.to_string()).and_then(|bytes| {
            let text = String::from_utf8(bytes).map_err(|_| "not UTF-8 text".to_string())?;
            if ini {
                Ok(Quest::from_ini(&text))
            } else {
                Quest::from_json(&text)
            }
        });
        match result {
            Ok(quest) => {
                self.note(format!("{}: {}", self.t("Відкрито", "Opened"), path.display()));
                self.quest = quest;
                self.saved = self.quest.clone();
                self.path = (!ini).then_some(path);
                self.selected = (!self.quest.steps.is_empty()).then_some(0);
                self.pan = Vec2::ZERO;
                self.help = false;
            }
            Err(e) => self.note(format!("{}: {} ({e})", self.t("Не відкрито", "Not opened"), path.display())),
        }
    }

    fn save(&mut self, ask: bool) {
        if ask || self.path.is_none() {
            let name = if self.quest.name.trim().is_empty() { "quest".to_string() } else { self.quest.name.trim().to_string() };
            let Some(path) = rfd::FileDialog::new().add_filter("DPQuest", &["dpquest"]).set_file_name(format!("{name}.dpquest")).save_file() else { return };
            self.path = Some(path);
        }
        let path = self.path.clone().unwrap();
        match std::fs::write(&path, self.quest.to_json()) {
            Ok(()) => {
                self.saved = self.quest.clone();
                self.note(format!("{}: {}", self.t("Збережено", "Saved"), path.display()));
            }
            Err(e) => self.note(format!("{}: {e}", self.t("Не збережено", "Not saved"))),
        }
    }

    fn add_step(&mut self, kind: Kind) {
        if self.quest.steps.len() >= MAX_STEPS {
            let text = self.t("У квесті може бути щонайбільше 16 кроків.", "A quest holds 16 steps at most.").to_string();
            self.note(text);
            return;
        }
        let mut step = Step::new(kind);
        let n = self.quest.steps.len();
        step.node = match self.selected.and_then(|i| self.quest.steps.get(i)) {
            Some(s) => [s.node[0] + NODE.x + 60.0, s.node[1]],
            None => [30.0 + (n % 3) as f32 * 250.0, 60.0 + (n / 3) as f32 * 140.0],
        };
        self.quest.steps.push(step);
        self.selected = Some(n);
    }

    fn remove_step(&mut self, index: usize) {
        self.quest.steps.remove(index);
        let removed = index as i32 + 1;
        for s in &mut self.quest.steps {
            for next in [&mut s.next_yes, &mut s.next_no] {
                if *next == removed {
                    *next = 0;
                } else if *next > removed {
                    *next -= 1;
                }
            }
        }
        self.selected = None;
    }

    fn run(&mut self) {
        if let Some(p) = self.quest.problems().iter().find(|p| p.error) {
            self.selected = p.step.or(self.selected);
            self.tab = 1;
            self.layout.bring(dock::Pane::Log);
            let text = format!("{}: {}", self.t("Не запущено", "Not run"), self.t(&p.uk, &p.en));
            self.note(text);
            return;
        }
        self.world.land();
        let _ = self.to_game.send(Request::Run { slot: STUDIO_SLOT, ini: self.quest.to_ini() });
    }

    fn poll_game(&mut self, ctx: &egui::Context) {
        while let Ok(answer) = self.from_game.try_recv() {
            match answer {
                Answer::State(state) => {
                    if self.game.is_none() {
                        self.note(format!("{} (UltimateFIXDP {})", self.t("Гру підключено", "The game is connected"), state.version));
                        let _ = self.to_game.send(Request::Lists);
                    }
                    if let Some(before) = &self.game {
                        if state.running && (before.step != state.step || !before.running) {
                            self.note(format!("{} {} {} {}", self.t("Крок", "Step"), state.step, self.t("із", "of"), state.steps));
                        } else if before.running && !state.running {
                            let text = self.t("Квест у грі закінчився або зупинений.", "The quest in the game ended or was stopped.").to_string();
                            self.note(text);
                        }
                    }
                    if state.in_game && !self.tiles_asked {
                        self.tiles_asked = true; // the map is read from the running game, once
                        for n in 0..64 {
                            let _ = self.to_game.send(Request::MapTile(n));
                        }
                    }
                    // inside a building the game's map shows a floor plan: asked for once per floor
                    let floor = (state.zone, state.set, state.floor);
                    if state.zone > 0 && self.plan_asked != Some(floor) {
                        self.plan_asked = Some(floor);
                        self.plan_pending = true;
                        let _ = self.to_game.send(Request::Plan(floor.0, floor.1, floor.2));
                    }
                    if state.in_game && !self.map_followed {
                        self.map_followed = true;
                        self.map_centre = [state.x, state.z];
                    }
                    self.game = Some(state);
                    self.waiting = false;
                }
                Answer::View(id) => self.world.connect(id),
                Answer::Offline => {
                    self.world.lost();
                    if self.game.take().is_some() {
                        let text = self.t("Гру відключено.", "The game is gone.").to_string();
                        self.note(text);
                    }
                    self.waiting = false;
                }
                Answer::Lists(lists) => {
                    self.sound_groups = lists.effects.iter().map(|e| model::sound_group(&e.1)).collect();
                    self.lists = Some(lists);
                }
                Answer::Tile(n, pixels) => {
                    let image = egui::ColorImage::from_rgba_unmultiplied([game::TILE, game::TILE], &pixels);
                    self.tiles[n] = Some(ctx.load_texture(format!("tile{n}"), image, egui::TextureOptions::LINEAR));
                }
                Answer::Plan(floor, found) => {
                    if self.plan_asked == Some(floor) {
                        self.plan_pending = false;
                        self.plan = found.map(|plan| {
                            let image = egui::ColorImage::from_rgba_unmultiplied([plan.picture.w, plan.picture.h], &plan.picture.rgba);
                            let texture = ctx.load_texture("plan", image, egui::TextureOptions::LINEAR);
                            let mut plan = *plan;
                            plan.picture.rgba = Vec::new(); // the picture lives in the texture now
                            (plan, texture)
                        });
                    }
                }
                Answer::Done("sound") => {} // it is heard in the game
                Answer::Done(what) => {
                    let text = match what {
                        "run" => self.t("Квест надіслано в гру й запущено з першого кроку.", "The quest was sent to the game and started from its first step."),
                        "stop" => self.t("Квест зупинено.", "The quest was stopped."),
                        _ => self.t("Йорка перенесено.", "York was moved."),
                    }
                    .to_string();
                    self.note(text);
                }
                Answer::Failed(e) => {
                    if !e.starts_with("map tile") && e != "lists" && e != "view" && e != "sound" {
                        self.note(format!("{}: {e}", self.t("Гра не відповіла", "The game did not answer")));
                    }
                }
            }
        }
        if !self.waiting && self.asked_at.elapsed() > Duration::from_millis(1000) {
            self.asked_at = Instant::now();
            self.waiting = self.to_game.send(Request::State).is_ok();
        }
        ctx.request_repaint_after(Duration::from_millis(500));
    }

    // ---- small parts ---------------------------------------------------------------------------------------

    fn heading(ui: &mut egui::Ui, text: &str) {
        ui.add_space(6.0);
        ui.label(RichText::new(text).font(title(21.0)).color(LIGHT));
    }

    /// A flat row of a list, white with dark letters when chosen.
    fn list_row(ui: &mut egui::Ui, text: &str, chosen: bool, raised: bool) -> egui::Response {
        let (rect, response) = ui.allocate_exact_size(vec2(ui.available_width(), 31.0), Sense::click());
        let fill = if chosen { LIGHT } else if response.hovered() { HOVER } else if raised { RAISED } else { PANEL };
        ui.painter().rect_filled(rect, 0.0, fill);
        let galley = ui.painter().layout_no_wrap(text.to_string(), FontId::proportional(14.0), if chosen { INK } else { TEXT });
        ui.painter().with_clip_rect(rect.shrink2(vec2(8.0, 0.0))).galley(pos2(rect.left() + 10.0, rect.center().y - galley.size().y / 2.0), galley, TEXT);
        response
    }

    /// A quiet button of the top bar and the cards.
    fn outline(ui: &mut egui::Ui, text: &str, enabled: bool) -> egui::Response {
        ui.add_enabled(enabled, egui::Button::new(RichText::new(text).font(bold(14.0)).color(if enabled { TEXT } else { FAINT })).fill(BUTTON).stroke(Stroke::NONE).min_size(vec2(0.0, 32.0)))
    }

    /// One line of the properties: the name at the left, the field at the right.
    fn prop(ui: &mut egui::Ui, label: &str, add: impl FnOnce(&mut egui::Ui)) {
        ui.horizontal(|ui| {
            let (rect, _) = ui.allocate_exact_size(vec2(LABEL_W, 26.0), Sense::hover());
            ui.painter().text(rect.left_center(), egui::Align2::LEFT_CENTER, label, FontId::proportional(13.0), MUTED);
            add(ui);
        });
    }

    fn text_prop(ui: &mut egui::Ui, label: &str, value: &mut String, rows: usize) {
        Self::prop(ui, label, |ui| {
            let edit = if rows > 1 { egui::TextEdit::multiline(value).desired_rows(rows) } else { egui::TextEdit::singleline(value) };
            ui.add(edit.desired_width(f32::INFINITY).margin(vec2(8.0, 4.0)));
        });
    }

    fn number(ui: &mut egui::Ui, value: &mut i32, range: std::ops::RangeInclusive<i32>) {
        ui.add(egui::DragValue::new(value).range(range));
    }

    /// One of the game's own sounds, or none. With the game's list: a button that opens the list with a search, where a click on
    /// a row takes the sound and plays it in the game, so a sound is chosen by ear. Without the list: a field for the number.
    /// Under it "listen", "stop" and "none". Gives back what is to be asked of the game. `salt` tells the rows of a pane apart.
    #[allow(clippy::too_many_arguments)]
    fn sound_prop(ui: &mut egui::Ui, label: &str, value: &mut Option<i32>, music: bool, salt: usize, names: Option<&Vec<(i32, String)>>, online: bool, english: bool) -> Option<Request> {
        let t = |uk: &'static str, en: &'static str| if english { en } else { uk };
        let count = if music { model::MUSIC } else { model::EFFECTS };
        let play = |n: i32| if music { Request::Music(Some(n)) } else { Request::Sound(n) };
        let stop = || if music { Request::Music(None) } else { Request::SoundStop };
        let mut ask = None;
        let mut gone = false;
        Self::prop(ui, label, |ui| match names.filter(|l| !l.is_empty()) {
            Some(list) => {
                let text = match *value {
                    None => t("немає · вибрати", "none · choose").to_string(),
                    Some(n) => list.iter().find(|e| e.0 == n).map(|e| format!("{n} · {}", e.1)).unwrap_or_else(|| n.to_string()),
                };
                let id = egui::Id::new(("sound_pick", music, salt));
                // the look of the lists beside it: the name at the left, the chevron at the right; then a small "remove"
                let width = (ui.available_width() - if value.is_some() { 32.0 } else { 0.0 }).max(60.0);
                let (rect, button) = ui.allocate_exact_size(vec2(width, 24.0), Sense::click());
                ui.painter().rect(rect, 0.0, if button.hovered() { HOVER } else { PANEL }, Stroke::new(1.0_f32, LINE), egui::StrokeKind::Inside);
                ui.painter().with_clip_rect(rect.shrink2(vec2(6.0, 0.0))).text(rect.left_center() + vec2(8.0, 0.0), egui::Align2::LEFT_CENTER, text, FontId::proportional(14.0), if value.is_some() { TEXT } else { FAINT });
                ui.painter().text(rect.right_center() - vec2(8.0, 0.0), egui::Align2::RIGHT_CENTER, "⌄", FontId::proportional(12.5), FAINT);
                let turn_id = id.with("turn");
                if button.clicked() {
                    ui.memory_mut(|m| m.toggle_popup(id));
                    ui.data_mut(|d| d.insert_temp(turn_id, true)); // the list opens turned to the chosen row
                }
                if value.is_some() && ui.add_sized([24.0, 24.0], egui::Button::new("×").fill(PANEL).stroke(Stroke::new(1.0_f32, LINE))).on_hover_text(t("Прибрати: крок без цього звуку.", "Remove: the step without this sound.")).clicked() {
                    gone = true;
                }
                let room = ui.ctx().screen_rect().bottom() - rect.bottom();
                let side = if room < 350.0 && rect.top() > room { egui::AboveOrBelow::Above } else { egui::AboveOrBelow::Below };
                egui::popup::popup_above_or_below_widget(ui, id, &button, side, egui::PopupCloseBehavior::CloseOnClickOutside, |ui| {
                    ui.set_min_width(rect.width().max(270.0));
                    let mut query = ui.data_mut(|d| d.get_temp::<String>(id).unwrap_or_default());
                    let hint = if online { t("Пошук · клік грає в грі", "Search · a click plays it in the game") } else { t("Пошук: назва або номер", "Search: a name or a number") };
                    let typed = ui.add(egui::TextEdit::singleline(&mut query).hint_text(hint).desired_width(f32::INFINITY).margin(vec2(8.0, 4.0))).changed();
                    ui.data_mut(|d| d.insert_temp(id, query.clone()));
                    let rows: Vec<&(i32, String)> = list.iter().filter(|e| model::sound_fits(&query, e.0, &e.1)).collect();
                    if rows.is_empty() {
                        ui.label(RichText::new(t("Нічого не знайдено.", "Nothing found.")).color(FAINT));
                    }
                    let row_height = 31.0 + ui.spacing().item_spacing.y;
                    let mut area = egui::ScrollArea::vertical().max_height(row_height * 8.0).auto_shrink([false, true]);
                    if typed {
                        area = area.vertical_scroll_offset(0.0);
                    } else if ui.data_mut(|d| d.remove_temp::<bool>(turn_id)).is_some() {
                        let at = rows.iter().position(|e| Some(e.0) == *value).unwrap_or(0);
                        area = area.vertical_scroll_offset((at as f32 - 3.0).max(0.0) * row_height);
                    }
                    area.show_rows(ui, 31.0, rows.len(), |ui, range| {
                        for e in &rows[range] {
                            let group = model::SOUND_GROUPS[model::sound_group(&e.1)];
                            let text = if music { format!("{} · {}", e.0, e.1) } else { format!("{} · {}  ·  {}", e.0, e.1, if english { group.2 } else { group.1 }) };
                            if Self::list_row(ui, &text, *value == Some(e.0), false).clicked() {
                                *value = Some(e.0);
                                if online {
                                    ask = Some(play(e.0));
                                }
                            }
                        }
                    });
                });
            }
            None => {
                let mut n = value.unwrap_or(-1);
                let field = egui::DragValue::new(&mut n).range(-1..=count - 1).custom_formatter(|v, _| if v < 0.0 { "-".to_string() } else { format!("{v:.0}") });
                if ui.add_sized([56.0, 24.0], field).changed() {
                    *value = (n >= 0).then_some(n);
                }
                let range = if value.is_some() { format!("0–{}", count - 1) } else { t("немає", "none").to_string() };
                ui.label(RichText::new(range).color(FAINT).size(13.0));
            }
        });
        if gone {
            *value = None;
            if online {
                ask = Some(stop()); // what was listened to does not go on without its row
            }
        }
        if value.is_some() {
            Self::prop(ui, "", |ui| {
                let button = |text: &str| egui::Button::new(text.to_string()).fill(PANEL).stroke(Stroke::new(1.0_f32, LINE));
                let off = t("Гру не підключено.", "The game is not connected.");
                if ui.add_enabled(online, button(t("Слухати", "Listen"))).on_hover_text(t("Грає в грі зараз.", "Plays in the game now.")).on_disabled_hover_text(off).clicked() {
                    ask = value.map(play);
                }
                let what = if music { t("Гра повертає музику місця.", "The game gives the area its own music back.") } else { t("Звук у грі замовкає.", "The sound falls silent in the game.") };
                if ui.add_enabled(online, button(t("Стоп", "Stop"))).on_hover_text(what).on_disabled_hover_text(off).clicked() {
                    ask = Some(stop());
                }
            });
        }
        ask
    }

    fn place_fields(ui: &mut egui::Ui, place: &mut Place) {
        let w = (ui.available_width() - 12.0) / 3.0;
        for value in [&mut place.x, &mut place.y, &mut place.z] {
            ui.add_sized([w, 24.0], egui::DragValue::new(value).speed(0.5).max_decimals(1));
        }
    }

    /// A closed or open section: its name, a summary of what it holds, a chevron.
    fn section(ui: &mut egui::Ui, name: &str, summary: &str, open: &mut bool) {
        let (rect, response) = ui.allocate_exact_size(vec2(ui.available_width(), 30.0), Sense::click());
        ui.painter().rect_filled(rect, 0.0, if response.hovered() { HOVER } else { RAISED });
        ui.painter().text(rect.left_center() + vec2(10.0, 0.0), egui::Align2::LEFT_CENTER, name, bold(14.0), TEXT);
        let tail = format!("{summary}   {}", if *open { "⌄" } else { "›" });
        ui.painter().text(rect.right_center() - vec2(10.0, 0.0), egui::Align2::RIGHT_CENTER, tail, FontId::proportional(12.5), FAINT);
        if response.clicked() {
            *open = !*open;
        }
    }

    fn name_of(list: Option<&Vec<(i32, String)>>, id: i32) -> String {
        match list.and_then(|l| l.iter().find(|e| e.0 == id)) {
            Some((_, name)) => format!("{id} · {name}"),
            None => id.to_string(),
        }
    }

    fn next_name(next: i32, english: bool) -> String {
        match next {
            0 => if english { "the next step".into() } else { "наступний крок".into() },
            -1 => if english { "the end".into() } else { "кінець".into() },
            n => format!("{} {n}", if english { "step" } else { "крок" }),
        }
    }

    fn next_combo(ui: &mut egui::Ui, id: &str, next: &mut i32, count: usize, english: bool) {
        egui::ComboBox::from_id_salt(id).selected_text(Self::next_name(*next, english)).width(ui.available_width()).show_ui(ui, |ui| {
            ui.selectable_value(next, 0, Self::next_name(0, english));
            ui.selectable_value(next, -1, Self::next_name(-1, english));
            for n in 1..=count as i32 {
                ui.selectable_value(next, n, Self::next_name(n, english));
            }
        });
    }

    // ---- the bar ---------------------------------------------------------------------------------------------

    fn top_bar(&mut self, ctx: &egui::Context) {
        egui::TopBottomPanel::top("top").exact_height(60.0).frame(egui::Frame::new().fill(PANEL).inner_margin(egui::Margin::symmetric(16, 0)).stroke(Stroke::new(1.0_f32, HAIR))).show(ctx, |ui| {
            ui.horizontal_centered(|ui| {
                ui.label(RichText::new("DPQuest Studio").font(title(28.0)).color(LIGHT));
                ui.add_space(8.0);
                ui.scope(|ui| {
                    ui.visuals_mut().widgets.inactive.weak_bg_fill = Color32::TRANSPARENT;
                    ui.visuals_mut().widgets.inactive.bg_stroke = Stroke::NONE;
                    ui.visuals_mut().widgets.inactive.fg_stroke = Stroke::new(1.0_f32, MUTED);
                    ui.menu_button(self.t("Файл", "File"), |ui| {
                        if ui.button(self.t("Новий", "New")).clicked() {
                            self.quest = Quest::default();
                            self.saved = self.quest.clone();
                            self.path = None;
                            self.selected = Some(0);
                            ui.close_menu();
                        }
                        if ui.button(self.t("Відкрити…", "Open…")).clicked() {
                            ui.close_menu();
                            if let Some(path) = rfd::FileDialog::new().add_filter("DPQuest", &["dpquest"]).add_filter("missionN.ini", &["ini"]).pick_file() {
                                self.open(path);
                            }
                        }
                        if ui.button(self.t("Зберегти   Ctrl+S", "Save   Ctrl+S")).clicked() {
                            ui.close_menu();
                            self.save(false);
                        }
                        if ui.button(self.t("Зберегти як…", "Save as…")).clicked() {
                            ui.close_menu();
                            self.save(true);
                        }
                    });
                    ui.menu_button(self.t("Правка", "Edit"), |ui| {
                        let chosen = self.selected.filter(|&i| i < self.quest.steps.len());
                        if ui.add_enabled(chosen.is_some(), egui::Button::new(self.t("Дублювати крок", "Duplicate the step"))).clicked() {
                            if self.quest.steps.len() < MAX_STEPS {
                                let mut copy = self.quest.steps[chosen.unwrap()].clone();
                                copy.node[1] += NODE.y + 30.0;
                                self.quest.steps.push(copy);
                                self.selected = Some(self.quest.steps.len() - 1);
                            }
                            ui.close_menu();
                        }
                        if ui.add_enabled(chosen.is_some(), egui::Button::new(self.t("Видалити крок", "Delete the step"))).clicked() {
                            self.remove_step(chosen.unwrap());
                            ui.close_menu();
                        }
                    });
                    ui.menu_button(self.t("Квест", "Quest"), |ui| {
                        if ui.button(self.t("Властивості квесту", "Quest properties")).clicked() {
                            self.selected = None;
                            ui.close_menu();
                        }
                        if ui.button(self.t("Перевірити", "Check")).clicked() {
                            self.tab = 1;
                            self.layout.bring(dock::Pane::Log);
                            ui.close_menu();
                        }
                    });
                    ui.menu_button(self.t("Вікно", "Window"), |ui| self.window_menu(ui));
                    ui.menu_button(self.t("Довідка", "Help"), |ui| {
                        if ui.button(self.t("Як зробити квест", "How to make a quest")).clicked() {
                            self.help = true;
                            ui.close_menu();
                        }
                        if ui.button(if self.english { "Українська" } else { "English" }).clicked() {
                            self.english = !self.english;
                            ui.close_menu();
                        }
                    });
                });
                let name = self.path.as_ref().and_then(|p| p.file_name()).map(|n| n.to_string_lossy().to_string()).unwrap_or_else(|| self.t("новий квест", "new quest").to_string());
                let changed = self.quest != self.saved;
                ui.label(RichText::new(format!("{name}{}", if changed { self.t(" · не збережено", " · not saved") } else { "" })).color(if changed { AMBER } else { FAINT }));
                ui.add_space(8.0);
                // only where the bar has room for it; the same list is in the menu "Window"
                if ui.available_width() > 760.0 {
                ui.scope(|ui| {
                    ui.visuals_mut().widgets.inactive.weak_bg_fill = BUTTON;
                    ui.visuals_mut().widgets.inactive.bg_stroke = Stroke::NONE;
                    self.arrangement_button(ui);
                });
                }

                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    let online = self.game.is_some();
                    let run = egui::Button::new(RichText::new(self.t("Запустити в грі", "Run in the game")).font(bold(14.0)).color(if online { Color32::WHITE } else { FAINT })).fill(if online { ACCENT } else { BUTTON }).stroke(Stroke::NONE).min_size(vec2(136.0, 32.0));
                    if ui.add_enabled(online, run).clicked() {
                        self.run();
                    }
                    if Self::outline(ui, self.t("Зупинити", "Stop"), online).clicked() {
                        let _ = self.to_game.send(Request::Stop { slot: STUDIO_SLOT });
                    }
                    if Self::outline(ui, self.t("Перевірити", "Check"), true).clicked() {
                        self.tab = 1;
                        self.layout.bring(dock::Pane::Log);
                        let count = self.quest.problems().len();
                        let text = if count == 0 { self.t("Перевірка: зауважень немає.", "Check: nothing to remark.").to_string() } else { format!("{}: {count}", self.t("Перевірка, зауважень", "Check, remarks")) };
                        self.note(text);
                    }
                    ui.add_space(8.0);
                    let (dot, text) = match &self.game {
                        Some(g) if g.in_game => (LIGHT, self.t("Гру підключено", "Game connected")),
                        Some(_) => (AMBER, self.t("Гра в меню", "Game in a menu")),
                        None => (FAINT, self.t("Гру не знайдено", "No game")),
                    };
                    ui.label(text);
                    let (rect, _) = ui.allocate_exact_size(vec2(9.0, 9.0), Sense::hover());
                    ui.painter().circle_filled(rect.center(), 4.5, dot);
                });
            });
        });
    }

    // ---- blocks and objects --------------------------------------------------------------------------------

    /// The blocks a quest is built of: a click adds one.
    pub fn blocks_pane(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical().show(ui, |ui| {
            ui.spacing_mut().item_spacing.y = 4.0;
            let hint = self.t("Пошук блоків", "Search blocks").to_string();
            egui::Frame::new().stroke(Stroke::new(1.0_f32, LINE)).corner_radius(0).show(ui, |ui| {
                ui.add(egui::TextEdit::singleline(&mut self.search).hint_text(hint).desired_width(f32::INFINITY).margin(vec2(9.0, 5.0)).frame(false));
            });
            let needle = self.search.to_lowercase();
            let blocks = [
                (0, Kind::Talk, "Розмова з вибором", "Talk with a choice"),
                (0, Kind::Line, "Репліка й анімація", "A line and a motion"),
                (1, Kind::Reach, "Гравець у зоні", "The player in a zone"),
                (1, Kind::Wait, "Настала година", "The hour has come"),
                (2, Kind::Fish, "Спіймати рибу", "Catch fish"),
                (2, Kind::Darts, "Очки в дартсі", "Score at darts"),
                (2, Kind::HaveItem, "Мати предмет", "Have an item"),
                (2, Kind::HaveMoney, "Мати гроші", "Have money"),
                (2, Kind::Drive, "Сісти за кермо", "Drive a car"),
                (2, Kind::Defeat, "Здолати ворогів", "Defeat enemies"),
                (0, Kind::Scene, "Заставка", "A scene"),
            ];
            for (group, uk, en) in [(0, "Дії", "Actions"), (1, "Умови", "Conditions"), (2, "Завдання", "Goals")] {
                let shown: Vec<_> = blocks.iter().filter(|b| b.0 == group && (needle.is_empty() || b.2.to_lowercase().contains(&needle) || b.3.to_lowercase().contains(&needle))).collect();
                if shown.is_empty() {
                    continue;
                }
                Self::heading(ui, self.t(uk, en));
                for b in shown {
                    if Self::list_row(ui, self.t(b.2, b.3), false, true).clicked() {
                        self.add_step(b.1);
                    }
                }
            }
            ui.add_space(2.0);
            ui.label(RichText::new(self.t("Клік додає блок на полотно. У квесті до 16 кроків.", "A click adds the block to the canvas. A quest holds up to 16 steps.")).color(FAINT).size(13.0));
        });
    }

    /// The quest itself and its steps in their order.
    pub fn steps_pane(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical().show(ui, |ui| {
            ui.spacing_mut().item_spacing.y = 4.0;
            if Self::list_row(ui, self.t("Квест · властивості", "Quest · properties"), self.selected.is_none(), false).clicked() {
                self.selected = None;
            }
            for i in 0..self.quest.steps.len() {
                let s = &self.quest.steps[i];
                let what = self.kind_word(s.kind);
                let name = if s.title.trim().is_empty() { format!("{}. {what}", i + 1) } else { format!("{}. {}", i + 1, s.title.trim()) };
                if Self::list_row(ui, &name, self.selected == Some(i), false).clicked() {
                    self.selected = Some(i);
                }
            }
        });
    }

    // ---- the map -----------------------------------------------------------------------------------------------

    /// The marks of the quest on the map: (step, which, x, z, radius in world units).
    fn marks(&self) -> Vec<(usize, u8, f32, f32, f32)> {
        let mut out = Vec::new();
        for (i, s) in self.quest.steps.iter().enumerate() {
            if let Some(p) = s.character_at.filter(|_| s.kind.has_character()) {
                out.push((i, 0, p.x, p.z, 0.0));
            }
            if s.kind == Kind::Reach && s.target != Place::default() {
                out.push((i, 1, s.target.x, s.target.z, s.radius as f32 * 4.0)); // the runner counts about 4 units to a metre
            }
            if let Some(p) = s.teleport {
                out.push((i, 2, p.x, p.z, 0.0));
            }
        }
        out
    }

    fn map(&mut self, ui: &mut egui::Ui) {
        // In a building the pane shows what the game's own map shows there: the plan of York's floor. The numbers of a place
        // are the building's own then, so the town's view is put aside and comes back with the town.
        let floor = self.game.as_ref().filter(|g| g.zone > 0).map(|g| (g.zone, g.set, g.floor));
        let plan_here = floor.is_some() && self.plan.as_ref().is_some_and(|(p, _)| Some(p.key) == floor);
        match (floor.is_some(), self.map_town) {
            (true, None) => {
                self.map_town = Some((self.map_centre, self.map_scale));
                self.plan_fitted = None;
                self.map_scale = 2.0;
                if let Some(g) = &self.game {
                    self.map_centre = [g.x, g.z];
                }
            }
            (false, Some((centre, scale))) => {
                self.map_town = None;
                self.map_centre = centre;
                self.map_scale = scale;
            }
            _ => {}
        }
        ui.horizontal(|ui| {
            let title_text = match floor {
                Some((_, _, f)) if plan_here => format!("{} · {}", self.t("План будівлі", "Plan of the building"), plan::floor_label(f)),
                Some(_) => self.t("План будівлі", "Plan of the building").to_string(),
                None => self.t("Мапа Ґрінвейла", "Map of Greenvale").to_string(),
            };
            ui.label(RichText::new(title_text).font(title(21.0)).color(LIGHT));
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                ui.spacing_mut().item_spacing.x = 4.0;
                let york = self.game.as_ref().filter(|g| g.in_game).map(|g| [g.x, g.z]);
                if Self::outline(ui, self.t("До Йорка", "To York"), york.is_some()).clicked() {
                    self.map_centre = york.unwrap();
                }
                if Self::outline(ui, "+", true).clicked() {
                    self.map_scale *= 1.5;
                }
                if Self::outline(ui, "−", true).clicked() {
                    self.map_scale /= 1.5;
                }
            });
        });
        let tall = if ui.available_height().is_finite() { (ui.available_height() - 52.0).max(160.0) } else { 200.0 };
        let (rect, response) = ui.allocate_exact_size(vec2(ui.available_width(), tall), Sense::click_and_drag());
        let painter = ui.painter_at(rect);
        painter.rect_filled(rect, 0.0, BG);
        if response.hovered() {
            let scroll = ui.ctx().input(|i| i.smooth_scroll_delta.y);
            if scroll != 0.0 {
                self.map_scale *= (scroll * 0.004).exp();
            }
        }
        if let Some((plan, _)) = self.plan.as_ref().filter(|_| plan_here && self.plan_fitted != floor) {
            // a new floor: the whole plan in the pane
            let (corner, size) = plan.world();
            self.plan_fitted = floor;
            self.map_centre = [corner[0] + size[0] / 2.0, corner[1] + size[1] / 2.0];
            self.map_scale = (rect.width() / size[0].max(1.0)).min(rect.height() / size[1].max(1.0)) * 0.94;
        }
        self.map_scale = if floor.is_some() { self.map_scale.clamp(0.05, 24.0) } else { self.map_scale.clamp(0.0026, 0.6) };
        let scale = self.map_scale;
        let centre = self.map_centre;
        let to_screen = |x: f32, z: f32| rect.center() + vec2((x - centre[0]) * scale, (z - centre[1]) * scale); // z grows down the map
        let to_world = |p: Pos2| [centre[0] + (p.x - rect.center().x) / scale, centre[1] + (p.y - rect.center().y) / scale];

        if floor.is_some() {
            match self.plan.as_ref().filter(|_| plan_here) {
                Some((plan, texture)) => {
                    let (corner, size) = plan.world();
                    let on_screen = Rect::from_min_size(to_screen(corner[0], corner[1]), vec2(size[0] * scale, size[1] * scale));
                    painter.image(texture.id(), on_screen, Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0)), Color32::WHITE);
                }
                None => {
                    let text = self.t("Гра не дала плану цього поверху. Позначки й стрілка показані за числами місця.", "The game gave no plan of this floor. The marks and the arrow are shown by the numbers of the place.");
                    painter.text(rect.center_top() + vec2(0.0, 14.0), egui::Align2::CENTER_TOP, text, FontId::proportional(12.5), FAINT);
                }
            }
        } else {
            // the game's own map: 8 x 8 tiles of 10000 units from -40000
            let mut any = false;
            for (n, tile) in self.tiles.iter().enumerate() {
                let Some(texture) = tile else { continue };
                any = true;
                let min = to_screen(-40000.0 + (n % 8) as f32 * 10000.0, -40000.0 + (n / 8) as f32 * 10000.0);
                let tile_rect = Rect::from_min_size(min, Vec2::splat(10000.0 * scale));
                if tile_rect.intersects(rect) {
                    painter.image(texture.id(), tile_rect, Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0)), Color32::WHITE);
                }
            }
            if !any {
                let text = if self.game.is_some() { self.t("Мапа завантажується з гри…", "The map is loading from the game…") } else { self.t("Мапа з'явиться, коли підключиться гра", "The map appears once the game is connected") };
                painter.text(rect.center(), egui::Align2::CENTER_CENTER, text, FontId::proportional(12.5), FAINT);
            }
        }

        // a step's numbers belong to its zone: in a building only the steps of that building are marked, in the town the others
        let area = floor.map(|f| f.0);
        let steps = &self.quest.steps;
        let marks: Vec<_> = self.marks().into_iter().filter(|m| steps.get(m.0).is_some_and(|s| match area { Some(a) => s.zone < 0 || s.zone == a, None => s.zone <= 0 })).collect();
        let pointer = response.interact_pointer_pos();
        if response.drag_started() {
            self.map_drag = pointer.and_then(|p| marks.iter().find(|m| (to_screen(m.2, m.3) - p).length() < 12.0).map(|m| (m.0, m.1)));
            if let Some((step, _)) = self.map_drag {
                self.selected = Some(step);
            }
        }
        if response.dragged() {
            match (self.map_drag, pointer) {
                (Some((step, which)), Some(p)) => {
                    let [x, z] = to_world(p);
                    let s = &mut self.quest.steps[step];
                    match which {
                        0 => {
                            if let Some(place) = &mut s.character_at {
                                place.x = x;
                                place.z = z;
                            }
                        }
                        1 => {
                            s.target.x = x;
                            s.target.z = z;
                        }
                        _ => {
                            if let Some(place) = &mut s.teleport {
                                place.x = x;
                                place.z = z;
                            }
                        }
                    }
                }
                _ => {
                    let d = response.drag_delta();
                    self.map_centre = [centre[0] - d.x / scale, centre[1] - d.y / scale];
                }
            }
        }
        if response.drag_stopped() {
            self.map_drag = None;
        }
        if response.clicked() {
            // a click puts the chosen step there; the height is York's, the best guess there is from above
            if let (Some(p), Some(index)) = (pointer, self.selected.filter(|&i| i < self.quest.steps.len())) {
                let [x, z] = to_world(p);
                let y = self.game.as_ref().map(|g| g.y).unwrap_or(0.0);
                let s = &mut self.quest.steps[index];
                if s.kind.has_character() {
                    let yaw = s.character_at.map(|c| c.yaw).unwrap_or(0.0);
                    s.own = 0;
                    s.character_at = Some(Place { x, y: s.character_at.map(|c| c.y).unwrap_or(y), z, yaw });
                    if let Some(a) = area {
                        s.zone = a; // the numbers are this building's
                    }
                } else if s.kind == Kind::Reach {
                    s.target = Place { x, y: if s.target == Place::default() { y } else { s.target.y }, z, yaw: 0.0 };
                    if let Some(a) = area {
                        s.zone = a;
                    }
                }
            }
        }

        for (step, which, x, z, radius) in marks {
            let at = to_screen(x, z);
            if !rect.expand(30.0).contains(at) {
                continue;
            }
            let colour = if self.selected == Some(step) { LIGHT } else { LINE };
            if radius > 0.0 {
                painter.circle(at, (radius * scale).max(6.0), Color32::from_rgba_unmultiplied(0xF4, 0xF4, 0xF2, 26), Stroke::new(1.5_f32, if self.selected == Some(step) { LIGHT } else { FAINT }));
            }
            // a pin: a drop with the step's number
            let head = at - vec2(0.0, 14.0);
            painter.add(egui::Shape::convex_polygon(vec![at, head + vec2(-7.0, 3.0), head + vec2(7.0, 3.0)], colour, Stroke::NONE));
            let edge = Stroke::new(if self.selected == Some(step) { 2.0_f32 } else { 1.0_f32 }, Color32::WHITE);
            if which == 2 { // where York is put: a square, as on the editor page
                painter.rect(Rect::from_center_size(head, Vec2::splat(18.0)), 0.0, colour, edge, egui::StrokeKind::Middle);
            } else {
                painter.circle(head, 9.0, colour, edge);
            }
            painter.text(head, egui::Align2::CENTER_CENTER, (step + 1).to_string(), FontId::proportional(11.0), if self.selected == Some(step) { INK } else { Color32::WHITE });
        }
        if let Some(g) = self.game.as_ref().filter(|g| g.in_game) {
            let at = to_screen(g.x, g.z);
            let (sin, cos) = g.yaw.sin_cos();
            let ahead = vec2(sin, cos); // the heading on the map, z down
            let side = vec2(-ahead.y, ahead.x);
            painter.add(egui::Shape::convex_polygon(vec![at + ahead * 11.0, at - ahead * 7.0 + side * 7.0, at - ahead * 3.0, at - ahead * 7.0 - side * 7.0], Color32::WHITE, Stroke::new(1.5_f32, PANEL)));
            let quest = if g.running { format!("{} {} / {} · {:02}:{:02}", self.t("квест: крок", "quest: step"), g.step, g.steps, g.hour, g.minute) } else { format!("{:02}:{:02}", g.hour, g.minute) };
            let galley = painter.layout_no_wrap(quest, FontId::proportional(11.0), if g.running { LIGHT } else { MUTED });
            let tag = Rect::from_min_size(rect.left_bottom() + vec2(8.0, -8.0 - galley.size().y - 4.0), galley.size() + vec2(16.0, 4.0));
            painter.rect_filled(tag, 0.0, Color32::from_rgba_unmultiplied(11, 11, 12, 205));
            painter.galley(tag.min + vec2(8.0, 2.0), galley, MUTED);
        }
        ui.label(RichText::new(self.t("Біла стрілка — Йорк. Клацніть на мапі, щоб поставити туди вибраний крок; мітку можна перетягнути.", "The white arrow is York. Click the map to put the chosen step there; a mark can be dragged.")).color(FAINT).size(13.0));
    }

    // ---- the properties ----------------------------------------------------------------------------------

    /// The properties of the chosen step, or of the quest when no step is chosen.
    pub fn props_pane(&mut self, ui: &mut egui::Ui) {
        // the fields need their width: a pane narrower than that scrolls sideways instead of cutting them
        let width = ui.available_width().max(300.0);
        egui::ScrollArea::both().auto_shrink([false, false]).show(ui, |ui| {
            ui.set_width(width);
            let here = self.game.as_ref().filter(|g| g.in_game).map(|g| Place { x: g.x, y: g.y, z: g.z, yaw: g.yaw });
            let view = self.game.as_ref().filter(|g| g.in_game).and_then(|g| g.view);
            let english = self.english;
            let t = |uk: &'static str, en: &'static str| if english { en } else { uk };

            let Some(index) = self.selected.filter(|&i| i < self.quest.steps.len()) else {
                Self::heading(ui, t("Властивості · Квест", "Properties · Quest"));
                Self::text_prop(ui, t("Назва", "Name"), &mut self.quest.name, 1);
                Self::text_prop(ui, t("Автор", "Author"), &mut self.quest.author, 1);
                Self::text_prop(ui, t("Банер на початку", "Start banner"), &mut self.quest.banner, 1);
                Self::text_prop(ui, t("Текст наприкінці", "Text at the end"), &mut self.quest.end_text, 2);
                let count = self.quest.steps.len();
                Self::prop(ui, t("Кроків", "Steps"), |ui| {
                    ui.label(RichText::new(format!("{count} {} {MAX_STEPS}", t("з", "of"))).color(MUTED));
                });
                Self::heading(ui, t("Опублікувати", "Publish"));
                ui.label(RichText::new(t("Квест зберігається в один файл .dpquest: дані без програмного коду. Покладіть його в теку мода, у підтеку quests, і гра його побачить.", "A quest is saved as one .dpquest file: data without program code. Put it into a mod's folder, in its quests subfolder, and the game sees it.")).color(MUTED));
                if Self::outline(ui, t("Зберегти як…", "Save as…"), true).clicked() {
                    self.save(true);
                }
                return;
            };

            let count = self.quest.steps.len();
            let residents = self.lists.as_ref().map(|l| l.residents.clone());
            let items = self.lists.as_ref().map(|l| l.items.clone());
            let cars = self.lists.as_ref().map(|l| l.cars.clone());
            let effects = self.lists.as_ref().map(|l| &l.effects).filter(|l| !l.is_empty());
            let music = self.lists.as_ref().map(|l| &l.music).filter(|l| !l.is_empty());
            let online = self.game.is_some();
            let mut listen: Option<Request> = None;
            let mut remove = false;
            let mut teleport_to = None;
            let step = &mut self.quest.steps[index];
            ui.add_space(4.0);
            ui.horizontal(|ui| {
                ui.label(RichText::new(format!("{} · {} {}", t("Властивості", "Properties"), t("крок", "step"), index + 1)).font(title(21.0)).color(LIGHT));
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    remove = ui.add(egui::Label::new(RichText::new(t("Видалити", "Delete")).color(FAINT).size(13.0)).sense(Sense::click())).clicked();
                });
            });
            let kinds = [(Kind::Talk, t("Розмова з вибором", "Talk with a choice")), (Kind::Line, t("Репліка й анімація", "A line and a motion")), (Kind::Reach, t("Гравець у зоні", "The player in a zone")), (Kind::Wait, t("Настала година", "The hour has come")),
                (Kind::Fish, t("Спіймати рибу", "Catch fish")),
                (Kind::Darts, t("Очки в дартсі", "Score at darts")),
                (Kind::HaveItem, t("Мати предмет", "Have an item")),
                (Kind::HaveMoney, t("Мати гроші", "Have money")),
                (Kind::Drive, t("Сісти за кермо", "Drive a car")),
                (Kind::Defeat, t("Здолати ворогів", "Defeat enemies")),
                (Kind::Scene, t("Заставка", "A scene")),
            ];
            let was_kind = step.kind;
            Self::prop(ui, t("Тип", "Kind"), |ui| {
                let now = kinds.iter().find(|k| k.0 == step.kind).map(|k| k.1).unwrap_or("");
                egui::ComboBox::from_id_salt("kind").selected_text(now).width(ui.available_width()).show_ui(ui, |ui| {
                    for (kind, name) in kinds {
                        ui.selectable_value(&mut step.kind, kind, name);
                    }
                });
            });
            if step.kind != was_kind && step.kind.has_character() && step.resident == 0 {
                step.resident = 6; // a scene can do without a character, a talk cannot
            }
            Self::text_prop(ui, if step.kind == Kind::Scene { t("Назва (для вас)", "Name (for you)") } else { t("Ціль для гравця", "Objective") }, &mut step.title, 1);
            if step.kind == Kind::Scene {
                let mut heard = None;
                Self::scene_props(ui, step, residents.as_ref(), here, view, english, effects, online, &mut heard);
                listen = heard.or(listen);
            }

            if step.kind.has_character() {
                Self::prop(ui, t("Персонаж", "Character"), |ui| {
                    egui::ComboBox::from_id_salt("resident").selected_text(Self::name_of(residents.as_ref(), step.resident)).width(ui.available_width()).show_ui(ui, |ui| match &residents {
                        Some(list) => {
                            for (id, name) in list {
                                ui.selectable_value(&mut step.resident, *id, format!("{id} · {name}"));
                            }
                        }
                        None => {
                            for id in 1..=49 {
                                ui.selectable_value(&mut step.resident, id, id.to_string());
                            }
                        }
                    });
                });
                Self::prop(ui, t("Місце", "Place"), |ui| {
                    let was = if step.own != 0 { 2 } else { step.character_at.is_some() as usize };
                    let mut placed = was;
                    let names = [t("перед Йорком", "in front of York"), t("у заданому місці", "at a set place"), t("сам мешканець, де він є", "the resident himself")];
                    egui::ComboBox::from_id_salt("placed").selected_text(names[placed]).width(ui.available_width()).show_ui(ui, |ui| {
                        for (i, name) in names.iter().enumerate() {
                            ui.selectable_value(&mut placed, i, *name);
                        }
                    });
                    if placed != was {
                        step.own = (placed == 2) as i32;
                        step.character_at = (placed == 1).then(|| here.unwrap_or_default());
                    }
                });
                if let Some(place) = &mut step.character_at {
                    Self::prop(ui, t("Позиція X / Y / Z", "Position X / Y / Z"), |ui| Self::place_fields(ui, place));
                    Self::prop(ui, "", |ui| {
                        let w = (ui.available_width() - 6.0) / 2.0;
                        if ui.add_enabled(here.is_some(), egui::Button::new(t("Тут, де Йорк", "Here, at York")).fill(PANEL).stroke(Stroke::new(1.0_f32, LINE)).min_size(vec2(w, 24.0))).clicked() {
                            *place = here.unwrap();
                        }
                        if ui.add_enabled(here.is_some(), egui::Button::new(t("Йорка сюди", "York to it")).fill(PANEL).stroke(Stroke::new(1.0_f32, LINE)).min_size(vec2(w, 24.0))).clicked() {
                            teleport_to = Some(*place);
                        }
                    });
                    Self::prop(ui, t("Поворот", "Heading"), |ui| {
                        let mut degrees = place.yaw.to_degrees().round();
                        if ui.add_sized([ui.available_width(), 24.0], egui::DragValue::new(&mut degrees).speed(1.0).suffix("°")).changed() {
                            place.yaw = degrees.to_radians();
                        }
                    });
                }
                Self::prop(ui, t("Анімація", "Motion"), |ui| {
                    ui.label(RichText::new(t("набір", "set")).color(FAINT));
                    Self::number(ui, &mut step.motion_set, 0..=3);
                    ui.label(RichText::new("№").color(FAINT));
                    Self::number(ui, &mut step.motion, 0..=200);
                });
                Self::text_prop(ui, t("Репліка", "Line"), &mut step.line, 2);
            }
            if step.kind == Kind::Talk {
                Self::text_prop(ui, t("Запитання", "Question"), &mut step.question, 2);
                Self::prop(ui, t("Відповіді", "Answers"), |ui| {
                    let w = (ui.available_width() - 6.0) / 2.0;
                    ui.add(egui::TextEdit::singleline(&mut step.yes).hint_text(t("Так", "Yes")).desired_width(w - 16.0).margin(vec2(8.0, 4.0)));
                    ui.add(egui::TextEdit::singleline(&mut step.no).hint_text(t("Ні", "No")).desired_width(w - 16.0).margin(vec2(8.0, 4.0)));
                });
                Self::text_prop(ui, t("Після «так»", "After \"yes\""), &mut step.after_yes, 1);
                Self::text_prop(ui, t("Після «ні»", "After \"no\""), &mut step.after_no, 1);
            }
            if step.kind == Kind::Reach {
                Self::prop(ui, t("Позиція X / Y / Z", "Position X / Y / Z"), |ui| Self::place_fields(ui, &mut step.target));
                Self::prop(ui, "", |ui| {
                    let w = (ui.available_width() - 6.0) / 2.0;
                    if ui.add_enabled(here.is_some(), egui::Button::new(t("Тут, де Йорк", "Here, at York")).fill(PANEL).stroke(Stroke::new(1.0_f32, LINE)).min_size(vec2(w, 24.0))).clicked() {
                        step.target = Place { yaw: 0.0, ..here.unwrap() };
                    }
                    if ui.add_enabled(here.is_some(), egui::Button::new(t("Йорка сюди", "York to it")).fill(PANEL).stroke(Stroke::new(1.0_f32, LINE)).min_size(vec2(w, 24.0))).clicked() {
                        teleport_to = Some(step.target);
                    }
                });
                Self::prop(ui, t("Радіус, метрів", "Radius, metres"), |ui| Self::number(ui, &mut step.radius, 1..=500));
                Self::prop(ui, t("Зона", "Zone"), |ui| {
                    Self::number(ui, &mut step.zone, -1..=200);
                    ui.label(RichText::new(t("−1 = будь-яка", "-1 = any")).color(FAINT).size(13.0));
                });
            }
            if step.kind == Kind::Wait {
                Self::prop(ui, t("Година", "Hour"), |ui| {
                    Self::number(ui, &mut step.hour, 0..=23);
                    ui.label(RichText::new(":00").color(FAINT));
                });
            }
            if step.kind == Kind::Fish {
                let fish = |id: i32| match id {
                    0 => t("будь-яка риба", "any fish").to_string(),
                    1 => t("будь-який улов", "any catch").to_string(),
                    _ => items.as_ref().and_then(|l| l.iter().find(|e| e.0 == id)).map(|e| e.1.clone()).unwrap_or_else(|| format!("№ {id}")),
                };
                Self::prop(ui, t("Що спіймати", "What to catch"), |ui| {
                    egui::ComboBox::from_id_salt("goalfish").selected_text(fish(step.goal_item)).width(ui.available_width()).show_ui(ui, |ui| {
                        for id in [0, 1, 117, 118, 119] {
                            ui.selectable_value(&mut step.goal_item, id, fish(id));
                        }
                    });
                });
            }
            if step.kind == Kind::HaveItem {
                Self::prop(ui, t("Предмет", "Item"), |ui| {
                    Self::number(ui, &mut step.goal_item, 1..=365);
                    let name = items.as_ref().and_then(|l| l.iter().find(|e| e.0 == step.goal_item)).map(|e| e.1.clone()).unwrap_or_default();
                    ui.label(RichText::new(name).color(FAINT).size(13.0));
                });
            }
            if step.kind.counts() {
                let (label, most) = match step.kind {
                    Kind::Darts => (t("Очки за одну гру", "Points in one game"), 9999),
                    Kind::HaveMoney => (t("Сума, $", "Sum, $"), 99999),
                    _ => (t("Скільки", "How many"), 99),
                };
                Self::prop(ui, label, |ui| Self::number(ui, &mut step.goal_count, 1..=most));
            }
            if step.kind == Kind::HaveMoney || (step.kind == Kind::HaveItem && step.goal_item > 66) {
                Self::prop(ui, t("Забрати", "Take it away"), |ui| {
                    let mut on = step.take != 0;
                    if ui.checkbox(&mut on, t("коли крок виконано", "when the step is done")).changed() {
                        step.take = on as i32;
                    }
                });
            }
            if step.kind.timed() {
                Self::prop(ui, t("Ліміт, секунд", "Limit, seconds"), |ui| {
                    let had = step.limit > 0;
                    Self::number(ui, &mut step.limit, 0..=3600);
                    if step.limit > 0 && !had && step.next_no == 0 {
                        step.next_no = -1; // out of time: the quest fails
                    }
                    ui.label(RichText::new(t("0 = немає", "0 = none")).color(FAINT).size(13.0));
                });
            }

            ui.add_space(4.0);
            let weather = [t("не міняти", "leave"), t("ясно", "clear"), t("хмарно", "cloudy"), t("дощ", "rain")];
            let mut parts: Vec<String> = Vec::new();
            if step.teleport.is_some() {
                parts.push(t("переносить Йорка", "moves York").into());
            }
            if step.set_hour >= 0 {
                parts.push(format!("{:02}:00", step.set_hour));
            }
            if step.weather > 0 {
                parts.push(weather[step.weather.clamp(0, 3) as usize].into());
            }
            if step.car > 0 {
                parts.push(t("машина", "a car").into());
            }
            if step.sound.is_some() {
                parts.push(t("звук", "a sound").into());
            }
            if step.music.is_some() {
                parts.push(t("музика", "music").into());
            }
            let summary = if parts.is_empty() { t("нічого не міняє", "changes nothing").to_string() } else { parts.join(" · ") };
            if self.screenshot.is_some() && self.open_begin {
                ui.scroll_to_cursor_animation(Some(egui::Align::TOP), egui::style::ScrollAnimation::none()); // a picture of the properties is taken of this part
            }
            Self::section(ui, t("Початок кроку", "When the step begins"), &summary, &mut self.open_begin);
            if self.open_begin {
                Self::prop(ui, t("Перенести Йорка", "Move York"), |ui| {
                    let mut on = step.teleport.is_some();
                    if ui.checkbox(&mut on, "").changed() {
                        step.teleport = on.then(|| here.unwrap_or_default());
                    }
                    if let Some(place) = &mut step.teleport {
                        if ui.add_enabled(here.is_some(), egui::Button::new(t("Тут, де Йорк", "Here, at York")).fill(PANEL).stroke(Stroke::new(1.0_f32, LINE))).clicked() {
                            *place = here.unwrap();
                        }
                    }
                });
                if let Some(place) = &mut step.teleport {
                    Self::prop(ui, t("Позиція X / Y / Z", "Position X / Y / Z"), |ui| Self::place_fields(ui, place));
                }
                Self::prop(ui, t("Година", "Hour"), |ui| {
                    Self::number(ui, &mut step.set_hour, -1..=23);
                    ui.label(RichText::new(t("−1 = не міняти", "-1 = leave")).color(FAINT).size(13.0));
                });
                Self::prop(ui, t("Погода", "Weather"), |ui| {
                    egui::ComboBox::from_id_salt("weather").selected_text(weather[step.weather.clamp(0, 3) as usize]).width(ui.available_width()).show_ui(ui, |ui| {
                        for (i, name) in weather.iter().enumerate() {
                            ui.selectable_value(&mut step.weather, i as i32, *name);
                        }
                    });
                });
                Self::prop(ui, t("Машина", "Car"), |ui| {
                    let now = if step.car == 0 { t("немає", "none").to_string() } else { Self::name_of(cars.as_ref(), step.car) };
                    egui::ComboBox::from_id_salt("car").selected_text(now).width(ui.available_width()).show_ui(ui, |ui| {
                        ui.selectable_value(&mut step.car, 0, t("немає", "none"));
                        for id in 1..=16 {
                            ui.selectable_value(&mut step.car, id, Self::name_of(cars.as_ref(), id));
                        }
                    });
                });
                if step.car > 0 {
                    let places = [t("позаду Йорка", "behind York"), t("далеко попереду", "well ahead"), t("у заданому місці", "at a set place")];
                    Self::prop(ui, t("Де машина", "Where the car is"), |ui| {
                        egui::ComboBox::from_id_salt("carplace").selected_text(places[step.car_place.clamp(0, 2) as usize]).width(ui.available_width()).show_ui(ui, |ui| {
                            for (i, name) in places.iter().enumerate() {
                                ui.selectable_value(&mut step.car_place, i as i32, *name);
                            }
                        });
                    });
                    if step.car_place == 2 {
                        Self::prop(ui, t("Позиція X / Y / Z", "Position X / Y / Z"), |ui| Self::place_fields(ui, &mut step.car_at));
                        Self::prop(ui, "", |ui| {
                            if ui.add_enabled(here.is_some(), egui::Button::new(t("Тут, де Йорк", "Here, at York")).fill(PANEL).stroke(Stroke::new(1.0_f32, LINE))).clicked() {
                                step.car_at = here.unwrap();
                            }
                        });
                    }
                }
            }

            if self.open_begin {
                listen = Self::sound_prop(ui, t("Звук", "Sound"), &mut step.sound, false, 1000, effects, online, english).or(listen);
                listen = Self::sound_prop(ui, t("Музика", "Music"), &mut step.music, true, 1000, music, online, english).or(listen);
                if step.music.is_some() {
                    Self::prop(ui, "", |ui| {
                        ui.label(RichText::new(t("Грає від цього кроку до кінця квесту; потім гра повертає музику місця.", "Plays from this step to the end of the quest; then the game gives the area its own music back.")).color(FAINT).size(13.0));
                    });
                }
            }

            let talk = step.kind == Kind::Talk;
            let branches = step.branches();
            let short = |next: i32| match next {
                0 => t("далі", "next").to_string(),
                -1 => t("кінець", "end").to_string(),
                n => n.to_string(),
            };
            let summary = if talk {
                format!("{} → {} · {} → {}", t("так", "yes"), short(step.next_yes), t("ні", "no"), short(step.next_no))
            } else if branches {
                format!("→ {} · {} → {}", short(step.next_yes), t("час вийшов", "out of time"), short(step.next_no))
            } else {
                format!("→ {}", short(step.next_yes))
            };
            Self::section(ui, t("Нагорода й перехід", "Reward and what follows"), &summary, &mut self.open_reward);
            if self.open_reward {
                Self::prop(ui, t("Предмет", "Item"), |ui| {
                    Self::number(ui, &mut step.give_item, 0..=365);
                    ui.label(RichText::new("×").color(FAINT));
                    Self::number(ui, &mut step.give_count, 1..=99);
                    let name = items.as_ref().and_then(|l| l.iter().find(|e| e.0 == step.give_item)).map(|e| e.1.clone()).unwrap_or_else(|| if step.give_item == 0 { t("немає", "none").to_string() } else { String::new() });
                    ui.label(RichText::new(name).color(FAINT).size(13.0));
                });
                Self::prop(ui, t("Гроші", "Money"), |ui| Self::number(ui, &mut step.money, 0..=99999));
                Self::prop(ui, if talk { t("Після «так»", "After \"yes\"") } else { t("Далі", "Then") }, |ui| Self::next_combo(ui, "nextyes", &mut step.next_yes, count, english));
                if branches {
                    Self::prop(ui, if talk { t("Після «ні»", "After \"no\"") } else { t("Час вийшов", "Out of time") }, |ui| Self::next_combo(ui, "nextno", &mut step.next_no, count, english));
                }
            }
            if let Some(p) = teleport_to {
                let _ = self.to_game.send(Request::Teleport { x: p.x, y: p.y, z: p.z, yaw: p.yaw });
            }
            if let Some(request) = listen {
                self.ask_sound(request);
            }
            if remove {
                self.remove_step(index);
            }
        });
    }

    /// The shots of a scene. A view is caught in the game: its camera, or the photo mode's, as it stands now.
    #[allow(clippy::too_many_arguments)]
    fn scene_props(ui: &mut egui::Ui, step: &mut Step, residents: Option<&Vec<(i32, String)>>, here: Option<Place>, view: Option<([f32; 3], [f32; 3], i32)>, english: bool, effects: Option<&Vec<(i32, String)>>, online: bool, heard: &mut Option<Request>) {
        let t = |uk: &'static str, en: &'static str| if english { en } else { uk };
        let button = |text: &str| egui::Button::new(text.to_string()).fill(PANEL).stroke(Stroke::new(1.0_f32, LINE));
        Self::prop(ui, t("Персонаж", "Character"), |ui| {
            let none = t("немає, лише Йорк", "none, only York").to_string();
            let now = if step.resident == 0 { none.clone() } else { Self::name_of(residents, step.resident) };
            egui::ComboBox::from_id_salt("scene_resident").selected_text(now).width(ui.available_width()).show_ui(ui, |ui| {
                ui.selectable_value(&mut step.resident, 0, none);
                match residents {
                    Some(list) => list.iter().for_each(|(id, name)| {
                        ui.selectable_value(&mut step.resident, *id, format!("{id} · {name}"));
                    }),
                    None => (1..=49).for_each(|id| {
                        ui.selectable_value(&mut step.resident, id, id.to_string());
                    }),
                }
            });
        });
        if step.resident != 0 {
            Self::prop(ui, t("Місце", "Place"), |ui| {
                let mut set = step.character_at.is_some();
                if ui.checkbox(&mut set, t("задане (інакше перед Йорком)", "set (else in front of York)")).changed() {
                    step.character_at = set.then(|| here.unwrap_or_default());
                }
            });
            if let Some(place) = &mut step.character_at {
                Self::prop(ui, t("Позиція X / Y / Z", "Position X / Y / Z"), |ui| Self::place_fields(ui, place));
                Self::prop(ui, "", |ui| {
                    if ui.add_enabled(here.is_some(), button(t("Тут, де Йорк", "Here, at York")).min_size(vec2(ui.available_width(), 24.0))).clicked() {
                        *place = here.unwrap();
                    }
                });
            }
        }
        let catch = |shot: &mut Shot| {
            if let Some((eye, target, fov)) = view {
                shot.camera = Place { x: eye[0], y: eye[1], z: eye[2], yaw: 0.0 };
                shot.target = Place { x: target[0], y: target[1], z: target[2], yaw: 0.0 };
                shot.fov = fov;
                if let (1, Some(york)) = (shot.relative, here) {
                    shot.from_york(york, true);
                }
            }
        };
        let (mut gone, mut up) = (None, None);
        for (k, shot) in step.shots.iter_mut().enumerate() {
            ui.push_id(("shot", k), |ui| {
                ui.add_space(4.0);
                ui.horizontal(|ui| {
                    ui.label(RichText::new(format!("{} {}", t("Кадр", "Shot"), k + 1)).font(bold(14.0)).color(LIGHT));
                    if ui.add_enabled(view.is_some(), button(t("Перезняти", "Catch again"))).clicked() {
                        catch(shot);
                    }
                    if ui.add_enabled(k > 0, button("↑")).clicked() {
                        up = Some(k);
                    }
                    if ui.add(button("✕")).clicked() {
                        gone = Some(k);
                    }
                });
                let seconds = |ui: &mut egui::Ui, tenths: &mut i32| {
                    let mut v = *tenths as f32 / 10.0;
                    if ui.add_sized([70.0, 24.0], egui::DragValue::new(&mut v).speed(0.1).range(0.0..=60.0).suffix(if english { " s" } else { " с" })).changed() {
                        *tenths = (v * 10.0).round() as i32;
                    }
                };
                Self::prop(ui, t("Камера", "Camera"), |ui| {
                    let mut on = shot.relative != 0;
                    if ui.add_enabled(here.is_some(), egui::Checkbox::new(&mut on, t("відносно Йорка", "from York"))).changed() {
                        shot.from_york(here.unwrap(), on);
                    }
                });
                if k > 0 {
                    Self::prop(ui, t("Камера їде сюди", "Camera comes in"), |ui| seconds(ui, &mut shot.glide));
                }
                Self::prop(ui, t("Тримати", "Hold"), |ui| seconds(ui, &mut shot.hold));
                Self::text_prop(ui, t("Репліка", "Line"), &mut shot.line, 2);
                let who = [t("ніхто", "nobody"), t("Йорк", "York"), t("персонаж", "the character")];
                Self::prop(ui, t("Хто рухається", "Who moves"), |ui| {
                    egui::ComboBox::from_id_salt("who").selected_text(who[shot.who.clamp(0, 2) as usize]).width(ui.available_width()).show_ui(ui, |ui| {
                        for (i, name) in who.iter().enumerate() {
                            ui.selectable_value(&mut shot.who, i as i32, *name);
                        }
                    });
                });
                if shot.who != 0 {
                    Self::prop(ui, t("Анімація", "Motion"), |ui| {
                        ui.label(RichText::new(t("набір", "set")).color(FAINT));
                        Self::number(ui, &mut shot.motion_set, 0..=3);
                        ui.label(RichText::new("№").color(FAINT));
                        Self::number(ui, &mut shot.motion, 0..=322);
                    });
                }
                if let Some(request) = Self::sound_prop(ui, t("Звук кадру", "The shot's sound"), &mut shot.sound, false, k, effects, online, english) {
                    *heard = Some(request);
                }
            });
        }
        if let Some(k) = up {
            step.shots.swap(k, k - 1);
        }
        if let Some(k) = gone {
            step.shots.remove(k);
        }
        ui.add_space(6.0);
        if ui.add_enabled(view.is_some() && step.shots.len() < model::MAX_SHOTS, button(t("Додати кадр", "Add a shot")).min_size(vec2(ui.available_width(), 28.0))).clicked() {
            let mut shot = Shot { hold: 30, motion_set: 1, ..Shot::default() };
            catch(&mut shot);
            step.shots.push(shot);
        }
        ui.label(RichText::new(t("Поставте камеру у фоторежимі гри (F5) і натисніть «Додати кадр»: кадр бере те, що видно зараз. Затемнення мод додає сам.", "Put the camera in the game's photo mode (F5) and press \"Add a shot\": it takes what is seen now. The mod adds the fades.")).color(FAINT).size(13.0));
    }

    // ---- the game's own sounds ------------------------------------------------------------------------------------

    /// Every effect and every piece of music of the game, by the names of its own tables. A click on a row plays it in the game,
    /// the button puts it into the chosen step. Only the number goes into the quest.
    /// A request about the game's sounds goes out; what is on in the game because of this program is remembered for "stop".
    fn ask_sound(&mut self, request: Request) {
        if let Request::Music(piece) = &request {
            self.heard_music = piece.is_some();
        }
        let _ = self.to_game.send(request);
    }

    pub fn sounds_pane(&mut self, ui: &mut egui::Ui) {
        let english = self.english;
        let t = |uk: &'static str, en: &'static str| if english { en } else { uk };
        let online = self.game.is_some();
        let none = Vec::new();
        let (effects, music) = self.lists.as_ref().map(|l| (&l.effects, &l.music)).unwrap_or((&none, &none));
        let groups = model::SOUND_GROUPS.len();
        let target = self.selected.filter(|&i| i < self.quest.steps.len());
        let mut play: Option<Request> = None;
        let mut put = false;
        let mut stop = false;
        // The arrows walk the rows and play each, while the pointer is over the pane and nothing but the search is typed into.
        let search_id = egui::Id::new("sound_search");
        let free = ui.memory(|m| m.focused().is_none_or(|id| id == search_id));
        let walk = if free && ui.rect_contains_pointer(ui.max_rect()) { ui.input(|i| i.key_pressed(egui::Key::ArrowDown) as i32 - i.key_pressed(egui::Key::ArrowUp) as i32) } else { 0 };
        ui.horizontal(|ui| {
            ui.add(egui::TextEdit::singleline(&mut self.sound_search).id(search_id).hint_text(t("Пошук: назва або номер", "Search: a name or a number")).desired_width(190.0).margin(vec2(8.0, 4.0)));
            stop = Self::outline(ui, t("Стоп", "Stop"), online).on_hover_text(t("Звук замовкає, музика місця повертається.", "The sound falls silent, the area gets its own music back.")).clicked();
            let label = match (self.sound_pick, target) {
                (Some((is_music, n)), Some(i)) => format!("{} {n} → {} {}", if is_music { t("Музику", "Music") } else { t("Звук", "Sound") }, t("крок", "step"), i + 1),
                _ => t("У вибраний крок", "Into the chosen step").to_string(),
            };
            put = Self::outline(ui, &label, self.sound_pick.is_some() && target.is_some()).clicked();
            if Self::outline(ui, t("Музика місця", "The area's music"), online).on_hover_text(t("Гра повертає музику місця, де стоїть Йорк.", "The game gives back the music of the place York is in.")).clicked() {
                play = Some(Request::Music(None));
            }
            let hint = if effects.is_empty() { "" } else if online { t("Клік або стрілки ↑ ↓ грають рядок у грі.", "A click or the arrows ↑ ↓ play a row in the game.") } else { t("Гру не підключено: слухати не можна.", "The game is not connected: nothing can be heard.") };
            ui.label(RichText::new(hint).color(FAINT).size(13.0));
        });
        ui.add_space(4.0);
        if effects.is_empty() {
            let text = if online {
                t("Гра не дала списку своїх звуків: потрібен мод тієї ж версії, що й ця програма.", "The game gave no list of its sounds: the mod must be of the same version as this program.")
            } else {
                t("Гру не підключено. Назви звуків дає сама гра: запустіть її з модом, і список з'явиться тут. Номер звуку (0–1030) чи музики (0–91) можна вписати у властивостях кроку й без гри.", "The game is not connected. The names of the sounds come from the game itself: start it with the mod and the list appears here. The number of a sound (0–1030) or of a piece of music (0–91) can be typed in the step's properties without the game.")
            };
            ui.label(RichText::new(text).color(MUTED));
        } else {
            let query = self.sound_search.trim().to_ascii_lowercase();
            let fits = |id: i32, name: &str| model::sound_fits(&query, id, name);
            // (music, number, name)
            let rows: Vec<(bool, i32, &str)> = if !query.is_empty() {
                effects.iter().map(|e| (false, e.0, e.1.as_str())).chain(music.iter().map(|e| (true, e.0, e.1.as_str()))).filter(|r| fits(r.1, r.2)).collect()
            } else if self.sound_group >= groups {
                music.iter().map(|e| (true, e.0, e.1.as_str())).collect()
            } else {
                effects.iter().zip(&self.sound_groups).filter(|(_, g)| **g == self.sound_group).map(|(e, _)| (false, e.0, e.1.as_str())).collect()
            };
            let height = ui.available_height().max(62.0);
            let left = (ui.available_width() * 0.4).min(220.0);
            // the row the arrows came to: chosen, played, and the list turned so that it is in sight
            let row_height = 31.0 + ui.spacing().item_spacing.y;
            let mut turn = None;
            if let Some(at) = model::sound_walk(rows.iter().position(|r| self.sound_pick == Some((r.0, r.1))), walk, rows.len()) {
                let (is_music, id, _) = rows[at];
                self.sound_pick = Some((is_music, id));
                if online {
                    play = Some(if is_music { Request::Music(Some(id)) } else { Request::Sound(id) });
                }
                turn = Some((at as f32 * row_height - (height - row_height) / 2.0).max(0.0));
            }
            ui.horizontal_top(|ui| {
                ui.allocate_ui_with_layout(vec2(left, height), egui::Layout::top_down(egui::Align::Min), |ui| {
                    egui::ScrollArea::vertical().id_salt("sound_groups").auto_shrink([false, false]).show(ui, |ui| {
                        for g in 0..=groups {
                            let (word, count) = match model::SOUND_GROUPS.get(g) {
                                Some(group) => (if english { group.2 } else { group.1 }, self.sound_groups.iter().filter(|x| **x == g).count()),
                                None => (t("музика гри", "the game's music"), music.len()),
                            };
                            if count == 0 {
                                continue;
                            }
                            if Self::list_row(ui, &format!("{word} · {count}"), query.is_empty() && self.sound_group == g, false).clicked() {
                                self.sound_group = g;
                                self.sound_search.clear();
                            }
                        }
                    });
                });
                ui.allocate_ui_with_layout(vec2(ui.available_width(), height), egui::Layout::top_down(egui::Align::Min), |ui| {
                    if rows.is_empty() {
                        ui.label(RichText::new(t("Нічого не знайдено.", "Nothing found.")).color(FAINT));
                    }
                    let mut area = egui::ScrollArea::vertical().id_salt(("sound_rows", self.sound_group, query.len())).auto_shrink([false, false]);
                    if let Some(offset) = turn {
                        area = area.vertical_scroll_offset(offset);
                    }
                    area.show_rows(ui, 31.0, rows.len(), |ui, range| {
                        for &(is_music, id, name) in &rows[range] {
                            let text = if is_music && !query.is_empty() { format!("{} {id} · {name}", t("музика", "music")) } else { format!("{id} · {name}") };
                            if Self::list_row(ui, &text, self.sound_pick == Some((is_music, id)), false).clicked() {
                                self.sound_pick = Some((is_music, id));
                                if online {
                                    play = Some(if is_music { Request::Music(Some(id)) } else { Request::Sound(id) });
                                }
                            }
                        }
                    });
                });
            });
        }
        if stop {
            self.ask_sound(Request::SoundStop);
            if self.heard_music {
                self.ask_sound(Request::Music(None));
            }
        }
        if let Some(request) = play {
            self.ask_sound(request);
        }
        if let (true, Some((is_music, n)), Some(i)) = (put, self.sound_pick, target) {
            let step = &mut self.quest.steps[i];
            if is_music {
                step.music = model::music_ok(Some(n));
            } else {
                step.sound = model::effect_ok(Some(n));
            }
            self.open_begin = true;
            let text = format!("{} {n} → {} {}", if is_music { self.t("Музику", "Music") } else { self.t("Звук", "Sound") }, self.t("крок", "step"), i + 1);
            self.note(text);
        }
    }

    // ---- the log -----------------------------------------------------------------------------------------------

    pub fn log_pane(&mut self, ui: &mut egui::Ui) {
        let problems = self.quest.problems();
        ui.horizontal(|ui| {
            let names = [self.t("Журнал гри", "Game log").to_string(), format!("{} ({})", self.t("Помилки", "Problems"), problems.len()), self.t("Тексти", "Texts").to_string()];
            for (i, name) in names.iter().enumerate() {
                let chosen = self.tab == i;
                let response = ui.add(egui::Label::new(RichText::new(name).font(bold(15.0)).color(if chosen { Color32::WHITE } else { FAINT })).sense(Sense::click()));
                if chosen {
                    let r = response.rect;
                    ui.painter().rect_filled(Rect::from_min_max(pos2(r.left(), r.bottom() + 3.0), pos2(r.right(), r.bottom() + 6.0)), 0.0, ACCENT_TEXT);
                }
                if response.clicked() {
                    self.tab = i;
                }
                ui.add_space(12.0);
            }
        });
        ui.add_space(8.0);
        egui::ScrollArea::vertical().stick_to_bottom(self.tab == 0).show(ui, |ui| {
            ui.set_width(ui.available_width());
            match self.tab {
                0 => {
                    for line in &self.log {
                        ui.label(RichText::new(line).color(MUTED));
                    }
                }
                1 => {
                    if problems.is_empty() {
                        ui.label(RichText::new(self.t("Зауважень немає.", "Nothing to remark.")).color(TEXT));
                    }
                    for p in problems {
                        let text = match p.step {
                            Some(i) => format!("{} {}: {}", self.t("Крок", "Step"), i + 1, self.t(&p.uk, &p.en)),
                            None => self.t(&p.uk, &p.en).to_string(),
                        };
                        if ui.add(egui::Label::new(RichText::new(text).color(if p.error { CORAL } else { AMBER })).sense(Sense::click())).clicked() {
                            self.selected = p.step;
                        }
                    }
                }
                _ => {
                    for (i, s) in self.quest.steps.iter().enumerate() {
                        for text in [&s.title, &s.line, &s.question, &s.yes, &s.no, &s.after_yes, &s.after_no] {
                            if !text.trim().is_empty() {
                                ui.label(RichText::new(format!("{}. {}", i + 1, text.trim())).color(MUTED));
                            }
                        }
                        for h in s.shots.iter().filter(|h| !h.line.trim().is_empty()) {
                            ui.label(RichText::new(format!("{}. {}", i + 1, h.line.trim())).color(MUTED));
                        }
                    }
                }
            }
        });
    }

    // ---- the canvas ---------------------------------------------------------------------------------------

    fn port_position(rect: Rect, branches: bool, yes: bool, zoom: f32) -> Pos2 {
        if branches {
            pos2(rect.right(), rect.top() + (if yes { 44.0 } else { 64.0 }) * zoom)
        } else {
            pos2(rect.right(), rect.top() + 54.0 * zoom)
        }
    }

    /// The quest as blocks joined by lines.
    pub fn graph_pane(&mut self, ui: &mut egui::Ui) {
        let area = ui.available_rect_before_wrap();
        let background = ui.allocate_rect(area, Sense::click_and_drag());
        if background.dragged() {
            self.pan += background.drag_delta();
        }
        if background.clicked() {
            self.selected = None;
        }
        let zoom = self.zoom;
        let painter = ui.painter_at(area);
        let origin = area.min.to_vec2() + self.pan;
        let rects: Vec<Rect> = self.quest.steps.iter().map(|s| Rect::from_min_size(pos2(s.node[0] * zoom, s.node[1] * zoom) + origin, NODE * zoom)).collect();
        let running = self.game.as_ref().filter(|g| g.running).map(|g| g.step as usize);
        let font = |size: f32| FontId::proportional(size * zoom);

        let curve = |from: Pos2, to: Pos2, color: Color32| {
            let bend = ((to.x - from.x).abs() * 0.5).max(40.0 * zoom);
            egui::epaint::CubicBezierShape::from_points_stroke([from, from + vec2(bend, 0.0), to - vec2(bend, 0.0), to], false, Color32::TRANSPARENT, Stroke::new(2.0_f32, color))
        };
        for (i, s) in self.quest.steps.iter().enumerate() {
            for yes in [true, false] {
                if !yes && !s.branches() {
                    continue;
                }
                let from = Self::port_position(rects[i], s.branches(), yes, zoom);
                let color = if yes { LIGHT } else { FAINT };
                match self.quest.target_of(i, yes) {
                    Some(to) => {
                        painter.add(curve(from, pos2(rects[to].left(), rects[to].top() + 14.0 * zoom), color));
                    }
                    None => {
                        painter.line_segment([from, from + vec2(26.0 * zoom, 0.0)], Stroke::new(2.0_f32, color));
                        painter.text(from + vec2(32.0 * zoom, 0.0), egui::Align2::LEFT_CENTER, self.t("кінець", "end"), font(11.0), FAINT);
                    }
                }
            }
        }

        for i in 0..self.quest.steps.len() {
            let rect = rects[i];
            let response = ui.interact(rect, ui.id().with(("node", i)), Sense::click_and_drag());
            if response.dragged() {
                let d = response.drag_delta() / zoom;
                self.quest.steps[i].node[0] += d.x;
                self.quest.steps[i].node[1] += d.y;
            }
            if response.clicked() || response.drag_started() {
                self.selected = Some(i);
            }
            let s = self.quest.steps[i].clone();
            let selected = self.selected == Some(i);
            let now = running == Some(i + 1);
            painter.rect_filled(rect, 0.0, if selected { LIGHT } else { RAISED });
            let head = Rect::from_min_size(rect.min, vec2(rect.width(), 28.0 * zoom));
            painter.rect_stroke(rect, 0.0, Stroke::new(if now { 3.0_f32 } else { 1.0_f32 }, if now { ACCENT } else { LINE }), egui::StrokeKind::Inside);
            let (ink, second) = if selected { (INK, INK_MUTED) } else { (TEXT, MUTED) };
            let kind = match s.kind {
                Kind::Talk => self.t("Розмова", "Talk"),
                Kind::Line => self.t("Репліка", "Line"),
                Kind::Reach => self.t("Гравець у зоні", "Player in a zone"),
                Kind::Wait => self.t("Настала година", "The hour has come"),
                Kind::Fish => self.t("Спіймати рибу", "Catch fish"),
                Kind::Darts => self.t("Очки в дартсі", "Score at darts"),
                Kind::HaveItem => self.t("Мати предмет", "Have an item"),
                Kind::HaveMoney => self.t("Мати гроші", "Have money"),
                Kind::Drive => self.t("Сісти за кермо", "Drive a car"),
                Kind::Defeat => self.t("Здолати ворогів", "Defeat enemies"),
                Kind::Scene => self.t("Заставка", "A scene"),
            };
            painter.text(head.left_center() + vec2(10.0 * zoom, 0.0), egui::Align2::LEFT_CENTER, format!("{}. {kind}", i + 1), FontId::new(14.0 * zoom, egui::FontFamily::Name("bold".into())), ink);
            if now {
                painter.text(head.right_center() - vec2(10.0 * zoom, 0.0), egui::Align2::RIGHT_CENTER, self.t("іде зараз", "running"), font(12.0), ACCENT_TEXT);
            }
            let summary = match s.kind {
                Kind::Talk => if s.question.is_empty() { s.line.clone() } else { s.question.clone() },
                Kind::Line => s.line.clone(),
                Kind::Reach => format!("{:.0} · {:.0} · {:.0}   ·   {} {}", s.target.x, s.target.y, s.target.z, s.radius, self.t("м", "m")),
                Kind::Wait => format!("{:02}:00", s.hour),
                Kind::Scene => match s.shots.iter().find(|h| !h.line.trim().is_empty()) {
                    Some(h) => format!("{} {}   ·   {}", self.t("кадрів", "shots"), s.shots.len(), h.line.trim()),
                    None => format!("{} {}", self.t("кадрів", "shots"), s.shots.len()),
                },
                Kind::Drive => s.title.clone(),
                Kind::HaveItem => format!("№ {} × {}", s.goal_item, s.goal_count),
                Kind::HaveMoney => format!("$ {}", s.goal_count),
                Kind::Fish | Kind::Darts | Kind::Defeat => format!("× {}", s.goal_count),
            };
            let room = rect.width() - (if s.branches() { 54.0 } else { 20.0 }) * zoom;
            let galley = painter.layout(summary, font(13.0), second, room);
            let clip = Rect::from_min_max(rect.min + vec2(10.0, 35.0) * zoom, pos2(rect.min.x + 10.0 * zoom + room, rect.bottom() - 6.0 * zoom));
            painter.with_clip_rect(clip).galley(clip.min, galley, second);
            painter.circle_filled(pos2(rect.left(), rect.top() + 14.0 * zoom), 4.0 * zoom, MUTED);

            for yes in [true, false] {
                if !yes && !s.branches() {
                    continue;
                }
                let at = Self::port_position(rect, s.branches(), yes, zoom);
                let color = if selected { INK_MUTED } else if yes { LIGHT } else { FAINT };
                if s.kind == Kind::Talk {
                    painter.text(at - vec2(10.0 * zoom, 0.0), egui::Align2::RIGHT_CENTER, if yes { self.t("так", "yes") } else { self.t("ні", "no") }, font(11.0), color);
                } else if !yes {
                    painter.text(at - vec2(10.0 * zoom, 0.0), egui::Align2::RIGHT_CENTER, self.t("час вийшов", "out of time"), font(11.0), color);
                }
                let port = ui.interact(Rect::from_center_size(at, Vec2::splat(18.0)), ui.id().with(("port", i, yes)), Sense::drag());
                painter.circle_filled(at, (if port.hovered() || port.dragged() { 7.0 } else { 5.0 }) * zoom, color);
                if port.drag_started() {
                    self.linking = Some((i, yes));
                }
                if port.dragged() {
                    if let Some(pointer) = ui.ctx().pointer_interact_pos() {
                        painter.add(curve(at, pointer, Color32::WHITE));
                    }
                }
                if port.drag_stopped() {
                    if let (Some((from, from_yes)), Some(pointer)) = (self.linking.take(), ui.ctx().pointer_interact_pos()) {
                        if let Some(to) = rects.iter().position(|r| r.contains(pointer)) {
                            let next = if to == from + 1 { 0 } else { to as i32 + 1 };
                            let step = &mut self.quest.steps[from];
                            *(if from_yes { &mut step.next_yes } else { &mut step.next_no }) = next;
                        }
                    }
                }
            }
        }

        painter.text(area.left_bottom() + vec2(14.0, -12.0), egui::Align2::LEFT_BOTTOM, self.t("Блоки тягаються. Зв'язок тягніть від кружечка. Тло тягнеться.", "Drag the blocks. Pull a link from the dot. The background pans."), FontId::proportional(12.0), FAINT);

        // the zoom, bottom right
        let mut x = area.right() - 12.0;
        for (label, change) in [("+", 1.15_f32), ("", 0.0), ("−", 1.0 / 1.15)] {
            let text = if label.is_empty() { format!("{:.0} %", self.zoom * 100.0) } else { label.to_string() };
            let w = if label.is_empty() { 56.0 } else { 28.0 };
            let rect = Rect::from_min_size(pos2(x - w, area.bottom() - 34.0), vec2(w, 24.0));
            let response = ui.interact(rect, ui.id().with(("zoom", label)), Sense::click());
            painter.rect(rect, 0.0, if response.hovered() { HOVER } else { CANVAS }, Stroke::new(1.0_f32, LINE), egui::StrokeKind::Inside);
            painter.text(rect.center(), egui::Align2::CENTER_CENTER, text, FontId::proportional(12.0), MUTED);
            if response.clicked() {
                self.zoom = if change == 0.0 { 1.0 } else { (self.zoom * change).clamp(0.5, 1.6) };
            }
            x -= w + 4.0;
        }

        // the first steps, for someone who has never made a quest
        if self.help {
            let card = Rect::from_min_size(pos2(area.left() + 14.0, area.bottom() - 46.0 - 122.0), vec2(430.0_f32.min(area.width() - 28.0), 122.0));
            ui.allocate_new_ui(egui::UiBuilder::new().max_rect(card), |ui| {
                egui::Frame::new().fill(RAISED).stroke(Stroke::new(1.0_f32, LINE)).corner_radius(0).inner_margin(egui::Margin::symmetric(14, 10)).show(ui, |ui| {
                    ui.set_width(card.width() - 28.0);
                    ui.spacing_mut().item_spacing.y = 3.0;
                    ui.horizontal(|ui| {
                        ui.label(RichText::new(self.t("Як зробити квест", "How to make a quest")).font(title(21.0)).color(LIGHT));
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            if ui.add(egui::Label::new(RichText::new(self.t("сховати ✕", "hide ✕")).color(FAINT)).sense(Sense::click())).clicked() {
                                self.help = false;
                            }
                        });
                    });
                    for (uk, en) in [
                        ("1. Додайте блоки зліва: кожен блок — один крок квесту.", "1. Add blocks at the left: each block is one step of the quest."),
                        ("2. З'єднайте їх: тягніть від кружечка до наступного блока.", "2. Join them: pull from the dot to the next block."),
                        ("3. Заповніть поля справа. Місце зручно вказати кліком на мапі.", "3. Fill in the fields at the right. A place is easiest set by a click on the map."),
                        ("4. Натисніть «Запустити в грі» й пройдіть квест.", "4. Press \"Run in the game\" and play the quest."),
                    ] {
                        ui.label(RichText::new(self.t(uk, en)).color(MUTED));
                    }
                });
            });
        }
        if self.quest.steps.is_empty() && !self.help {
            painter.text(area.center(), egui::Align2::CENTER_CENTER, self.t("Додайте перший блок зліва.", "Add the first block at the left."), FontId::proportional(15.0), FAINT);
        }
    }
}

impl eframe::App for Studio {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.poll_game(ctx);
        // A program started by another one is shown the way that one asked for, whatever the window was made with: once more here
        if self.screenshot.is_none() && self.frames < 3 {
            self.frames += 1;
            if self.frames == 2 {
                ctx.send_viewport_cmd(egui::ViewportCommand::Maximized(true));
            }
            ctx.request_repaint();
        }
        if ctx.input(|i| i.modifiers.command && i.key_pressed(egui::Key::S)) {
            self.save(false);
        }
        self.top_bar(ctx);
        self.game_tick(ctx);
        if self.show_pick && self.frames >= 4 {
            ctx.memory_mut(|m| m.open_popup(egui::Id::new(("sound_pick", false, 1000usize))));
        }
        self.panes(ctx);

        // --screenshot: a picture of the window after a few frames, then the program ends (for checking the look)
        if let Some(path) = self.screenshot.clone() {
            // (a floor plan that is on its way is waited for, but not for ever)
            if !(self.plan_pending && self.frames == 7 && self.started.elapsed().as_secs() < 20) {
                self.frames += 1;
            }
            if self.frames == 8 {
                ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
            }
            let image = ctx.input(|i| {
                i.events.iter().find_map(|e| match e {
                    egui::Event::Screenshot { image, .. } => Some(image.clone()),
                    _ => None,
                })
            });
            if let Some(image) = image {
                let _ = image::save_buffer(&path, image.as_raw(), image.width() as u32, image.height() as u32, image::ColorType::Rgba8);
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
            ctx.request_repaint();
        }
    }
}

fn main() -> eframe::Result {
    let mut port = 0u16;
    let mut open = None;
    let mut screenshot = None;
    let mut english = false;
    let mut pick = false; // --pick: with --screenshot and --pane Properties, the step's list of sounds is open in the picture
    let mut step = None; // --step N: the step chosen at the start, from 1
    let mut arrangement = None; // --layout N: one of the ready-made arrangements, 1 to 5
    let mut front = None; // --pane NAME: the pane brought to the front at the start, by its English name
    let mut size = [1280.0, 800.0]; // --size WxH: the window of a --screenshot
    #[cfg(not(windows))]
    let mut block: Option<PathBuf> = None; // --view FILE: a filled block in place of the game's, for a look at the page "Game"
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--port" => port = args.next().and_then(|v| v.parse().ok()).unwrap_or(0),
            "--screenshot" => screenshot = args.next().map(PathBuf::from),
            "--en" => english = true,
            "--pick" => pick = true,
            "--step" => step = args.next().and_then(|v| v.parse::<usize>().ok()),
            "--layout" => arrangement = args.next().and_then(|v| v.parse::<usize>().ok()).filter(|n| (1..=dock::PRESETS.len()).contains(n)),
            "--size" => {
                let asked: Vec<f32> = args.next().unwrap_or_default().split('x').filter_map(|v| v.parse().ok()).filter(|v| (620.0..=4000.0).contains(v)).collect();
                if let [w, h] = asked[..] {
                    size = [w, h];
                }
            }
            "--pane" => front = args.next().and_then(|v| dock::ALL.into_iter().find(|p| p.name(true).eq_ignore_ascii_case(&v))),
            #[cfg(not(windows))]
            "--view" => block = args.next().map(PathBuf::from),
            _ => open = Some(PathBuf::from(arg)),
        }
    }
    // Maximised: a size asked for in points could be larger than the screen at 125 or 150 % scaling, and the window was then
    // cut at the right. The size below is only what "restore" gives.
    let shot = screenshot.is_some();
    let icon = image::load_from_memory(include_bytes!("../assets/icon.png")).map(|i| i.to_rgba8()).map(|i| egui::IconData { width: i.width(), height: i.height(), rgba: i.into_raw() }).unwrap_or_default();
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default().with_title("DPQuest Studio").with_inner_size(size).with_min_inner_size([1000.0, 620.0]).with_maximized(!shot).with_icon(icon),
        ..Default::default()
    };
    eframe::run_native("DPQuest Studio", options, Box::new(move |cc| {
        #[allow(unused_mut)]
        let mut studio = Studio::new(cc, port, open, screenshot, english);
        if let Some(n) = arrangement {
            studio.layout.choose(n - 1);
        }
        if let Some(n) = step.filter(|&n| n >= 1 && n <= studio.quest.steps.len()) {
            studio.selected = Some(n - 1);
        }
        if let Some(pane) = front {
            studio.layout.bring(pane);
            studio.open_begin = pane == dock::Pane::Props; // the picture of the properties shows what a step begins with
        }
        studio.show_pick = pick && shot;
        if shot {
            studio.layout.quiet(); // a look for a picture leaves the user's arrangement alone
        }
        #[cfg(not(windows))]
        if let Some(file) = block {
            studio.world.demo(&file);
        }
        Ok(Box::new(studio))
    }))
}
