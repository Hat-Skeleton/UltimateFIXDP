//! The page "Game": the game's own picture in the middle of the window. The right mouse button and WASD fly the camera, a click
//! chooses a character or a place on the floor, and the quest's step takes it over.

use crate::view::{self, View};
use crate::*;

/// What the left button holds in the picture.
#[derive(Clone, Copy, PartialEq)]
enum Grab {
    Object(u32),     // the game's handle
    Mark(usize, u8), // a place of a quest's step: 0 the character, 1 the zone, 2 York's arrival
}

/// A thing being dragged over the level it stands on.
struct Drag {
    what: Grab,
    level: f32,
    offset: [f32; 2], // from the floor under the pointer to the thing's own place
    yaw: f32,
    last: [f32; 3],
    went: bool,
    /// The camera was taken for this drag (York's: the game's camera follows him, and the floor under a still pointer would run
    /// away for ever): the switches as they were before, to be given back when the drag ends.
    held: Option<u32>,
}

pub struct GameView {
    view: Option<View>,
    asked: Option<Instant>,
    picture: Option<egui::TextureHandle>,
    size: Vec2,
    proj: [f32; 16],
    objects: Vec<view::Object>,
    /// The chosen thing, by the game's handle.
    chosen: Option<u32>,
    spot: Option<[f32; 3]>,
    speed: u32,
    looking: bool,
    demo: bool,
    came: Instant,
    times: std::collections::VecDeque<Instant>,
    /// Thin frames of everything near, not only of what the pointer is on.
    all_wires: bool,
    drag: Option<Drag>,
    /// The newest edit the game has not been told yet: (action, handle, place, heading).
    wish: Option<(u32, u32, [f32; 3], f32)>,
    /// The game's answer to an edit, until it is told to the user.
    answer: Option<u32>,
    /// The numbers being typed or dragged in the fields of the chosen thing: X Y Z and the heading in degrees.
    fields: Option<(u32, [f32; 4])>,
    /// What is typed into the search of the world's list.
    search: String,
    /// The kinds of the world's list the user folded (true) or opened (false) himself.
    folds: std::collections::HashMap<&'static str, bool>,
}

impl GameView {
    pub fn new() -> GameView {
        GameView {
            view: None,
            asked: None,
            picture: None,
            size: vec2(1280.0, 720.0),
            proj: [0.0; 16],
            objects: Vec::new(),
            chosen: None,
            spot: None,
            speed: 100,
            looking: false,
            demo: false,
            came: Instant::now(),
            times: Default::default(),
            all_wires: false,
            drag: None,
            wish: None,
            answer: None,
            fields: None,
            search: String::new(),
            folds: Default::default(),
        }
    }
    pub fn connect(&mut self, id: u32) {
        self.view = View::open(id);
        self.came = Instant::now();
    }
    pub fn lost(&mut self) {
        if self.demo {
            return;
        }
        self.end_drag();
        *self = GameView { speed: self.speed, all_wires: self.all_wires, ..GameView::new() };
    }
    /// The window's look without the game: a filled block from a file.
    #[cfg(not(windows))]
    pub fn demo(&mut self, block: &std::path::Path) {
        self.view = View::from_file(block);
        self.demo = true;
        self.chosen = Some(0x30004);
    }

    /// The drag is over, however it ended: a camera held for it goes back to what it was.
    fn end_drag(&mut self) -> Option<Drag> {
        let d = self.drag.take()?;
        if let (Some(before), Some(v)) = (d.held, &self.view) {
            v.set_flags(before);
        }
        Some(d)
    }

    /// The camera back to the game: a quest is about to run.
    pub fn land(&self) {
        if let Some(v) = self.view.as_ref().filter(|v| v.state() & view::FREE != 0) {
            v.set_flags(0);
        }
    }

    fn take(&mut self, ctx: &egui::Context) {
        let Some(view) = &mut self.view else { return };
        if let Some(frame) = view.frame() {
            let image = egui::ColorImage { size: [frame.width, frame.height], pixels: frame.rgba.chunks_exact(4).map(|c| Color32::from_rgb(c[0], c[1], c[2])).collect() };
            self.size = vec2(frame.width as f32, frame.height as f32);
            self.proj = frame.proj;
            match &mut self.picture {
                Some(texture) => texture.set(image, egui::TextureOptions::LINEAR),
                None => self.picture = Some(ctx.load_texture("game", image, egui::TextureOptions::LINEAR)),
            }
            self.came = Instant::now();
            self.times.push_back(self.came);
        }
        while self.times.front().is_some_and(|t| t.elapsed() > Duration::from_secs(1)) {
            self.times.pop_front();
        }
        if let Some(objects) = view.objects() {
            self.objects = objects;
        }
        if let Some(answer) = view.edited() {
            self.answer = Some(answer);
        }
        if let Some((op, handle, at, yaw)) = self.wish {
            if view.edit(op, handle, at, yaw) {
                self.wish = None;
            }
        }
        if !view.in_game() {
            self.chosen = None;
            self.spot = None;
            self.end_drag();
            self.wish = None;
        }
    }

    /// The picture's size, pictures a second and how many things are near; nothing without a picture.
    pub fn summary(&self) -> Option<(Vec2, usize, usize)> {
        self.picture.as_ref().map(|_| (self.size, self.times.len(), self.objects.len()))
    }
    fn chosen_object(&self) -> Option<&view::Object> {
        self.chosen.and_then(|handle| self.objects.iter().find(|o| o.handle == handle))
    }
}

/// A thing of the world as it lies in the picture: its lines and the rectangle around them.
struct Seen {
    index: usize,
    lines: Vec<[Pos2; 2]>,
    bounds: Rect,
}

/// A kind of the world's list with more rows than this is folded at first.
const FOLD_FROM: usize = 12;

/// The order of the kinds in the world's list: York, the people, the cars, doors, items, buildings, the rest; animals and birds,
/// of which the game keeps hundreds far away, go last.
fn kind_rank(kind: u32) -> u8 {
    match kind {
        1 => 0,
        2 => 1,
        4 => 2,
        0x13 => 3,
        3 | 8 => 4,
        6 => 5,
        0x53 => 6,
        9 => 7,
        0x47 | 0x58 | 0x59 | 0x5F | 0x6C | 0x6F | 0x68 => 8,
        0x14 | 0x5A | 0x56 | 0x57 => 9,
        0x33 => 10,
        0x28 => 11,
        5 => 20,
        7 => 21,
        _ => 12,
    }
}

impl Studio {
    fn kind_name(&self, kind: u32) -> &'static str {
        match kind {
            1 => self.t("гравець", "the player"),
            2 => self.t("житель", "resident"),
            3 | 8 => self.t("ворог", "enemy"),
            4 => self.t("перехожий", "passer-by"),
            5 => self.t("тварина", "animal"),
            6 => self.t("собака", "dog"),
            7 => self.t("птах", "bird"),
            9 => self.t("машина на дорозі", "traffic car"),
            0x13 => self.t("персонаж", "character"),
            0x14 | 0x5A => self.t("предмет", "item"),
            0x28 => self.t("локація", "location"),
            0x33 => self.t("будинок", "house"),
            0x47 | 0x58 | 0x59 | 0x5F | 0x6C | 0x6F => self.t("двері", "door"),
            0x48 => self.t("вантаж", "freight"),
            0x49 => self.t("полиця", "shelf"),
            0x4A => self.t("важіль", "lever"),
            0x4B => self.t("світло", "light"),
            0x4C => self.t("вода", "water"),
            0x50 => self.t("замок", "padlock"),
            0x51 => self.t("манекен", "mannequin"),
            0x52 => self.t("схованка", "hiding place"),
            0x53 => self.t("автомобіль", "car"),
            0x54 => self.t("шахта", "shaft"),
            0x55 => self.t("ліфт", "elevator"),
            0x56 => self.t("ящик із предметом", "item box"),
            0x57 => self.t("ящик з інструментами", "toolbox"),
            0x5B => self.t("позначка", "mark"),
            0x5C => self.t("сигнал", "signal"),
            0x5D => self.t("годинник", "clock"),
            0x5E => self.t("вентилятор", "fan"),
            0x60 => self.t("шестерня", "gear"),
            0x62 => self.t("ціль", "target"),
            0x63 => self.t("телефон", "phone"),
            0x64..=0x66 | 0xA6 => self.t("трава", "grass"),
            0x68 => self.t("ворота", "gate"),
            0x69 => self.t("сітка", "wire net"),
            0x6A => self.t("телевізор", "TV set"),
            0x6B => self.t("кава", "coffee"),
            0x6D => self.t("ролета", "shutter"),
            0x6E => self.t("валіза", "suitcase"),
            0x70 => self.t("стовп", "pole"),
            0x9A => self.t("хатина", "hut"),
            0xBA => self.t("лісопилка", "lumber mill"),
            _ => self.t("об'єкт", "object"),
        }
    }
    fn object_name(&self, o: &view::Object) -> String {
        let kind = self.kind_name(o.kind);
        match o.kind {
            _ if !o.name.is_empty() => o.name.clone(),
            0x53 => format!("{kind} {}", o.subtype),
            1..=9 | 0x33 | 0x28 => kind.to_string(),
            k if kind == self.t("об'єкт", "object") => format!("{kind} {k:02X}"),
            _ => kind.to_string(),
        }
    }
    /// What the game answered to an edit, in plain words; nothing when it was done.
    fn edit_answer(&self, answer: u32) -> Option<&'static str> {
        Some(match answer {
            0 => return None,
            view::GONE => self.t("цього об'єкта в грі вже немає", "the game has this object no more"),
            view::FIXED => self.t("цей об'єкт гра пересунути не дає", "the game does not let this object be moved"),
            view::DRIVEN => self.t("цю машину зараз ведуть: спершу вийдіть із неї", "this car is being driven: leave it first"),
            view::FULL => self.t("пересунуто вже 128 об'єктів: поверніть щось на місце", "128 objects are moved already: put something back first"),
            _ => self.t("гра не прийняла це місце", "the game did not take this place"),
        })
    }

    /// What the picture needs every frame, whichever pane shows it.
    pub fn game_tick(&mut self, ctx: &egui::Context) {
        if !self.layout.has(dock::Pane::Game) && !self.layout.has(dock::Pane::World) && !self.layout.has(dock::Pane::Object) {
            return; // nobody looks: the game is not asked for pictures
        }
        if self.game.is_some() && self.world.view.is_none() && self.world.asked.is_none_or(|t| t.elapsed() > Duration::from_secs(3)) {
            self.world.asked = Some(Instant::now());
            let _ = self.to_game.send(Request::View);
        }
        self.world.take(ctx);
        if let Some(text) = self.world.answer.take().and_then(|a| self.edit_answer(a)) {
            self.note(text.to_string());
        }
        if self.world.view.is_some() {
            ctx.request_repaint_after(Duration::from_millis(15));
        }
    }

    /// The game's picture with its tools above it.
    pub fn game_pane(&mut self, ui: &mut egui::Ui) {
        egui::TopBottomPanel::top("game_tools").exact_height(46.0).frame(egui::Frame::new().fill(PANEL).inner_margin(egui::Margin::symmetric(12, 0)).stroke(Stroke::new(1.0_f32, HAIR))).show_inside(ui, |ui| {
            egui::ScrollArea::horizontal().show(ui, |ui| self.game_tools(ui));
        });
        egui::CentralPanel::default().frame(egui::Frame::new().fill(BG)).show_inside(ui, |ui| self.game_picture(ui));
    }

    /// The chosen thing of the world: its place, its heading, what a quest's step can take from it.
    pub fn object_pane(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical().show(ui, |ui| self.game_chosen(ui));
    }

    /// Everything the game keeps near, by kind; a click chooses it in the picture too.
    pub fn world_pane(&mut self, ui: &mut egui::Ui) {
        let hint = self.t("Пошук об'єктів", "Search objects").to_string();
        egui::Frame::new().stroke(Stroke::new(1.0_f32, LINE)).corner_radius(0).show(ui, |ui| {
            ui.add(egui::TextEdit::singleline(&mut self.world.search).hint_text(hint).desired_width(f32::INFINITY).margin(vec2(9.0, 5.0)).frame(false));
        });
        if self.world.objects.is_empty() {
            ui.add_space(6.0);
            let text = if self.game.is_some() { self.t("Об'єкти з'являться, коли гра покаже кадр.", "The objects appear once the game shows a picture.") } else { self.t("Об'єкти з'являться, коли підключиться гра.", "The objects appear once the game is connected.") };
            ui.label(RichText::new(text).color(FAINT));
            return;
        }
        let needle = self.world.search.to_lowercase();
        let york = self.game.as_ref().filter(|g| g.in_game).map(|g| [g.x, g.y, g.z]);
        // (the kind's place in the list, its name, the thing's name, handle, moved, metres from York)
        let mut rows: Vec<(u8, &'static str, String, u32, bool, Option<f32>)> = self.world.objects.iter().map(|o| {
            let far = york.map(|y| ((o.at[0] - y[0]).powi(2) + (o.at[1] - y[1]).powi(2) + (o.at[2] - y[2]).powi(2)).sqrt() / 4.0); // about 4 units to a metre
            (kind_rank(o.kind), self.kind_name(o.kind), self.object_name(o), o.handle, o.moved(), far)
        }).filter(|r| needle.is_empty() || r.1.to_lowercase().contains(&needle) || r.2.to_lowercase().contains(&needle)).collect();
        rows.sort_by(|a, b| a.0.cmp(&b.0).then(a.1.cmp(b.1)).then(a.5.unwrap_or(0.0).total_cmp(&b.5.unwrap_or(0.0))));
        egui::ScrollArea::vertical().show(ui, |ui| {
            ui.spacing_mut().item_spacing.y = 2.0;
            let mut from = 0;
            while from < rows.len() {
                let kind = rows[from].1;
                let count = rows[from..].iter().take_while(|r| r.1 == kind).count();
                // a long group is folded until the user opens it; a search shows what it found
                let mut open = !needle.is_empty() || !self.world.folds.get(kind).copied().unwrap_or(count > FOLD_FROM);
                let was = open;
                ui.add_space(4.0);
                Self::section(ui, kind, &count.to_string(), &mut open);
                if open != was {
                    self.world.folds.insert(kind, !open);
                }
                for (_, _, name, handle, moved, far) in rows[from..from + count].iter().filter(|_| open) {
                    let chosen = self.world.chosen == Some(*handle);
                    let response = Self::list_row(ui, name, chosen, false);
                    let tail = if *moved { self.t("пересунуто", "moved").to_string() } else { far.map(|m| format!("{m:.0} {}", self.t("м", "m"))).unwrap_or_default() };
                    ui.painter().text(response.rect.right_center() - vec2(10.0, 0.0), egui::Align2::RIGHT_CENTER, tail, FontId::proportional(12.5), if chosen { INK_MUTED } else { FAINT });
                    if response.clicked() {
                        self.world.chosen = Some(*handle);
                        self.world.spot = None;
                        self.world.fields = None;
                    }
                }
                from += count;
            }
        });
    }

    fn game_tools(&mut self, ui: &mut egui::Ui) {
        ui.horizontal_centered(|ui| {
            let state = self.world.view.as_ref().map(|v| v.state()).unwrap_or(0);
            let state = if state & view::QUIET != 0 { state & !(view::FREE | view::QUIET) } else { state }; // only held for a drag
            let ready = self.world.view.as_ref().is_some_and(|v| v.in_game());
            let mut wanted = None;
            // the way back, as the photo mode's own hint in the game promises; the mouse may be anywhere
            if state & view::FREE != 0 && ui.input(|i| i.key_pressed(egui::Key::Escape)) {
                wanted = Some(0);
            }
            for (bit, uk, en, tip_uk, tip_en) in [
                (view::FREE, "Вільна камера", "Free camera", "Камера відлітає від Йорка. Вимкніть, щоб повернути камеру гри.", "The camera leaves York. Switch it off to give it back to the game."),
                (view::FROZEN, "Зупинити час", "Stop the time", "Усе в грі завмирає, камера літає.", "Everything in the game stands still, the camera flies."),
                (view::NO_HUD, "Без інтерфейсу", "No interface", "Ховає знаки гри: мапу, здоров'я.", "Hides the game's signs: the map, the health."),
            ] {
                let on = state & bit != 0;
                let (uk, en) = if on && bit == view::FREE { ("Повернути камеру (Esc)", "Give the camera back (Esc)") } else { (uk, en) };
                let text = RichText::new(self.t(uk, en)).font(bold(14.0)).color(if !ready { FAINT } else if on { Color32::WHITE } else { TEXT });
                let button = egui::Button::new(text).fill(if on { ACCENT } else { BUTTON }).stroke(Stroke::NONE).min_size(vec2(0.0, 30.0));
                if ui.add_enabled(ready, button).on_hover_text(self.t(tip_uk, tip_en)).clicked() {
                    // time and signs go with the free camera; without it the picture is the game's own
                    wanted = Some(if on { if bit == view::FREE { 0 } else { state & !bit } } else { state | bit | view::FREE });
                }
            }
            if let (Some(flags), Some(v)) = (wanted, &self.world.view) {
                v.set_flags(flags);
            }
            ui.add_space(8.0);
            ui.label(RichText::new(self.t("Швидкість", "Speed")).color(MUTED));
            ui.add(egui::DragValue::new(&mut self.world.speed).range(10..=1000).speed(2).suffix(" %"));
            ui.add_space(8.0);
            self.wires_switch(ui);
        });
    }

    /// The switch "frames of everything": draws into whatever place it is given.
    fn wires_switch(&mut self, ui: &mut egui::Ui) {
        let on = self.world.all_wires;
        let text = RichText::new(self.t("Усі рамки", "All frames")).font(bold(14.0)).color(if on { INK } else { TEXT });
        let tip = self.t("Тонкі рамки всього, що гра тримає поруч: будинки, двері, предмети, машини.", "Thin frames of everything the game keeps near: houses, doors, items, cars.");
        if ui.add(egui::Button::new(text).fill(if on { LIGHT } else { BUTTON }).stroke(Stroke::NONE).min_size(vec2(0.0, 30.0))).on_hover_text(tip).clicked() {
            self.world.all_wires = !on;
        }
    }

    /// What is chosen in the picture and what can be done with it.
    fn game_chosen(&mut self, ui: &mut egui::Ui) {
        let object = self.world.chosen_object().cloned();
        if object.is_none() && self.world.spot.is_none() {
            ui.label(RichText::new(self.t("Тримайте праву кнопку миші й літайте: WASD, вище E, нижче Q, швидше Shift, коліщатко міняє швидкість. Esc повертає камеру Йорку.", "Hold the right mouse button and fly: WASD, up E, down Q, faster Shift, the wheel changes the speed. Esc gives the camera back.")).color(MUTED));
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new(self.t("Лівий клік вибирає об'єкт або місце на підлозі; вибране тягніть лівою кнопкою.", "A left click chooses an object or a place on the floor; drag the chosen one with the left button.")).color(MUTED));
                self.restore_all(ui);
            });
            return;
        }
        ui.horizontal_wrapped(|ui| match &object {
            Some(o) => self.object_fields(ui, o),
            None => self.spot_line(ui),
        });
        ui.horizontal_wrapped(|ui| self.step_takes(ui, object.as_ref()));
    }

    /// The chosen place on the floor, in one line.
    fn spot_line(&mut self, ui: &mut egui::Ui) {
        let Some(p) = self.world.spot else { return };
        ui.label(RichText::new(self.t("Місце на підлозі", "A place on the floor")).font(bold(15.0)).color(LIGHT));
        ui.label(RichText::new(format!("{:.1}  {:.1}  {:.1}", p[0], p[1], p[2])).color(MUTED));
        self.restore_all(ui);
    }

    /// The chosen thing: its name, the place and the heading as numbers one can change, and the way back.
    fn object_fields(&mut self, ui: &mut egui::Ui, o: &view::Object) {
        let what = if o.kind == 2 && o.resident > 0 { format!("{} · {} {}", o.name, self.kind_name(o.kind), o.resident) } else { self.object_name(o) };
        ui.label(RichText::new(what).font(bold(15.0)).color(LIGHT));
        let live = [o.at[0], o.at[1], o.at[2], o.yaw.to_degrees()];
        // while a number is typed or dragged it is the Studio's; otherwise it is what the game has
        let mut v = match self.world.fields {
            Some((handle, v)) if handle == o.handle => v,
            _ => live,
        };
        let (mut busy, mut changed) = (false, false);
        let heading = self.t("Напрям", "Heading");
        ui.add_enabled_ui(o.movable(), |ui| {
            for (i, name) in ["X", "Y", "Z", heading].into_iter().enumerate() {
                ui.label(RichText::new(name).color(MUTED));
                let field = if i < 3 { egui::DragValue::new(&mut v[i]).speed(0.25).range(-100000.0..=100000.0).max_decimals(1) } else { egui::DragValue::new(&mut v[i]).speed(1.0).range(-180.0..=180.0).max_decimals(0).suffix("°") };
                let r = ui.add(field);
                busy |= r.dragged() || r.has_focus();
                changed |= r.changed();
            }
        });
        if changed {
            self.world.wish = Some((view::PLACE, o.handle, [v[0], v[1], v[2]], v[3].to_radians()));
        }
        self.world.fields = busy.then_some((o.handle, v));
        if !o.movable() {
            let why = if o.kind == 0x53 { self.t("машину ведуть: її не пересунути", "the car is being driven: it cannot be moved") } else { self.t("гра пересунути не дає", "the game does not let it be moved") };
            ui.label(RichText::new(why).color(FAINT));
        }
        if o.moved() && Self::outline(ui, self.t("Повернути на місце", "Put it back"), true).on_hover_text(self.t("Туди, де об'єкт стояв до студії.", "Where the object stood before the Studio.")).clicked() {
            self.world.wish = Some((view::RESTORE, o.handle, o.at, o.yaw));
            self.world.fields = None;
        }
        self.restore_all(ui);
    }

    /// "Put everything back", shown when anything stands where the Studio put it.
    fn restore_all(&mut self, ui: &mut egui::Ui) {
        let moved = self.world.view.as_ref().map(|v| v.moved()).unwrap_or(0);
        if moved == 0 {
            return;
        }
        let text = format!("{} ({moved})", self.t("Повернути все", "Put everything back"));
        if Self::outline(ui, &text, true).on_hover_text(self.t("Усе, що пересунуто в студії, стає туди, де стояло.", "Everything moved in the Studio goes back where it stood.")).clicked() {
            self.world.wish = Some((view::RESTORE_ALL, 0, [0.0; 3], 0.0));
            self.world.fields = None;
        }
    }

    /// What the chosen step of the quest can take from the chosen thing or place.
    fn step_takes(&mut self, ui: &mut egui::Ui, object: Option<&view::Object>) {
        let york = self.world.objects.iter().find(|o| o.kind == 1).map(|o| o.at);
        // from a place to York, so that a character put there looks at him
        let facing = |p: [f32; 3]| york.map(|y| (y[0] - p[0]).atan2(y[2] - p[2])).unwrap_or(0.0);
        let place = object.map(|o| Place { x: o.at[0], y: o.at[1], z: o.at[2], yaw: o.yaw }).or(self.world.spot.map(|p| Place { x: p[0], y: p[1], z: p[2], yaw: facing(p) }));
        let Some(place) = place else { return };
        let Some(i) = self.selected.filter(|&i| i < self.quest.steps.len()) else {
            ui.label(RichText::new(self.t("Виберіть крок зліва, щоб узяти це в квест.", "Choose a step at the left to take this into the quest.")).color(FAINT));
            return;
        };
        ui.label(RichText::new(format!("{} {}:", self.t("Крок", "Step"), i + 1)).color(FAINT));
        let kind = self.quest.steps[i].kind;
        let mut done = None;
        if kind.has_character() {
            if let Some(o) = object.filter(|o| o.resident > 0) {
                if Self::outline(ui, self.t("Узяти цього жителя", "Take this resident"), true).clicked() {
                    self.quest.steps[i].resident = o.resident;
                    done = Some(self.t("жителя взято", "the resident is taken"));
                }
            }
            if Self::outline(ui, self.t("Поставити персонажа сюди", "Put the character here"), true).clicked() {
                self.quest.steps[i].character_at = Some(place);
                self.quest.steps[i].own = 0;
                done = Some(self.t("персонаж стане в цьому місці", "the character stands in this place"));
            }
        } else if kind == Kind::Reach {
            if Self::outline(ui, self.t("Зона тут", "The zone here"), true).clicked() {
                self.quest.steps[i].target = place;
                if let Some(g) = &self.game {
                    self.quest.steps[i].zone = g.zone;
                }
                done = Some(self.t("зона тепер тут", "the zone is here now"));
            }
        } else {
            ui.label(RichText::new(self.t("цьому кроку місце не потрібне", "this step needs no place")).color(FAINT));
        }
        if let Some(text) = done {
            self.note(format!("{} {}: {text}", self.t("Крок", "Step"), i + 1));
        }
    }

    /// The places of the chosen step that can be shown in the world: (which, place, radius in world units, name).
    fn step_marks(&self) -> Vec<(usize, u8, Place, f32, String)> {
        let Some(i) = self.selected.filter(|&i| i < self.quest.steps.len()) else { return Vec::new() };
        let s = &self.quest.steps[i];
        let mut out = Vec::new();
        if let Some(p) = s.character_at.filter(|_| s.kind.has_character() && s.own == 0) {
            out.push((i, 0, p, 0.0, self.t("Персонаж", "Character").to_string()));
        }
        // a zone of another part of the world has the same numbers and another place
        let here = s.zone < 0 || self.game.as_ref().is_none_or(|g| g.zone == s.zone);
        if s.kind == Kind::Reach && s.target != Place::default() && here {
            out.push((i, 1, s.target, s.radius as f32 * 4.0, format!("{} · {} {}", self.t("Зона", "Zone"), s.radius, self.t("м", "m")))); // about 4 units to a metre
        }
        if let Some(p) = s.teleport {
            out.push((i, 2, p, 0.0, self.t("Прибуття Йорка", "York's arrival").to_string()));
        }
        out
    }

    fn game_picture(&mut self, ui: &mut egui::Ui) {
        let area = ui.available_rect_before_wrap();
        let response = ui.allocate_rect(area, Sense::click_and_drag());
        let painter = ui.painter_at(area);
        let scale = ui.ctx().pixels_per_point();
        if let Some(v) = &self.world.view {
            v.ask((area.width() * scale) as u32, (area.height() * scale) as u32);
        }
        let shape = self.world.size;
        let k = (area.width() / shape.x).min(area.height() / shape.y);
        let rect = Rect::from_center_size(area.center(), shape * k);
        if let Some(texture) = &self.world.picture {
            painter.image(texture.id(), rect, Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0)), Color32::WHITE);
        }
        let in_game = self.world.view.as_ref().is_some_and(|v| v.in_game());
        if let Some(text) = self.picture_trouble() {
            let lines = painter.layout(text, FontId::proportional(15.0), TEXT, (area.width() - 80.0).max(100.0));
            let card = Rect::from_center_size(area.center(), lines.size() + vec2(32.0, 24.0));
            painter.rect_filled(card, 0.0, Color32::from_rgba_unmultiplied(8, 8, 10, 230));
            painter.galley(card.min + vec2(16.0, 12.0), lines, TEXT);
        }
        self.game_fly(ui, &response, in_game);
        if !in_game || self.world.picture.is_none() {
            self.world.end_drag();
            return;
        }

        let clip = ui.painter_at(rect);
        let proj = self.world.proj;
        let to = |p: [f32; 2]| rect.min + vec2(p[0] * rect.width(), p[1] * rect.height());
        let back = |p: Pos2| [(p.x - rect.left()) / rect.width(), (p.y - rect.top()) / rect.height()];
        let on_screen = |p: [f32; 3]| view::project(&proj, p).map(|(at, depth)| (to(at), depth));
        let flat = |lines: &[[[f32; 3]; 2]]| -> Vec<[Pos2; 2]> { lines.iter().filter_map(|l| view::segment(&proj, l[0], l[1])).map(|l| [to(l[0]), to(l[1])]).collect() };
        let around = |lines: &[[Pos2; 2]]| lines.iter().flatten().fold(Rect::NOTHING, |r, p| r.union(Rect::from_min_max(*p, *p))).intersect(rect);

        // everything near, as it lies in the picture
        let mut seen: Vec<Seen> = Vec::new();
        for (index, o) in self.world.objects.iter().enumerate() {
            let lines = flat(&o.wire());
            let place = on_screen(o.at);
            let bounds = match (lines.is_empty(), place) {
                (false, _) => around(&lines),
                (true, Some((at, _))) if rect.contains(at) => Rect::from_center_size(at, Vec2::splat(12.0)),
                _ => continue,
            };
            if !bounds.is_positive() {
                continue; // all of it lies outside the picture
            }
            seen.push(Seen { index, lines, bounds });
        }
        let pointer = response.hover_pos().filter(|p| rect.contains(*p) && !self.world.looking);
        let holds = |s: &Seen, p: Pos2| s.bounds.expand(3.0).contains(p);
        // under the pointer: the thing with the smallest frame, so that a cup can be taken from a table in a house
        let under = pointer.and_then(|p| seen.iter().filter(|s| holds(s, p)).min_by(|a, b| a.bounds.area().total_cmp(&b.bounds.area()))).map(|s| s.index);
        let chosen = self.world.chosen.and_then(|handle| seen.iter().find(|s| self.world.objects[s.index].handle == handle)).map(|s| s.index);

        // the places of the chosen step
        let marks = self.step_marks();
        let dragged_mark = self.world.drag.as_ref().and_then(|d| if let Grab::Mark(_, which) = d.what { Some(which) } else { None });
        let mut handles: Vec<(u8, Pos2, Place)> = Vec::new();
        for (_, which, place, radius, name) in &marks {
            let base = [place.x, place.y, place.z];
            let mut lines = Vec::new();
            view::ring_wire(base, if *radius > 0.0 { *radius } else { 4.0 }, 48, &mut lines);
            lines.push([base, [base[0], base[1] + 17.0, base[2]]]);
            if *which != 1 {
                lines.push([base, [base[0] + 9.0 * place.yaw.sin(), base[1], base[2] + 9.0 * place.yaw.cos()]]); // where it looks
            }
            let hot = dragged_mark == Some(*which);
            for l in flat(&lines) {
                clip.line_segment(l, Stroke::new(if hot { 2.0_f32 } else { 1.5 }, if hot { ACCENT_TEXT } else { LIGHT }));
            }
            let Some((top, _)) = on_screen([base[0], base[1] + 17.0, base[2]]) else { continue };
            let text = clip.layout_no_wrap(name.clone(), bold(13.0), INK);
            let tag = Rect::from_min_size(top - vec2(text.size().x * 0.5 + 6.0, text.size().y + 8.0), text.size() + vec2(12.0, 6.0));
            clip.rect_filled(tag, 0.0, if hot { ACCENT } else { LIGHT });
            clip.galley(tag.min + vec2(6.0, 3.0), text, INK);
            if let Some((foot, _)) = on_screen(base) {
                clip.circle_filled(foot, 4.0, if hot { ACCENT_TEXT } else { LIGHT });
                handles.push((*which, foot, *place));
                handles.push((*which, tag.center(), *place));
            }
        }

        // the frames: the chosen thing in red, the one under the pointer thin and light
        for s in &seen {
            let o = &self.world.objects[s.index];
            let (is_chosen, hot) = (chosen == Some(s.index), under == Some(s.index));
            if !is_chosen && !hot {
                if self.world.all_wires {
                    for l in &s.lines {
                        clip.line_segment(*l, Stroke::new(1.0_f32, Color32::from_rgba_unmultiplied(244, 244, 242, 70)));
                    }
                } else if (1..=8).contains(&o.kind) {
                    if let Some((at, _)) = on_screen(o.at) {
                        clip.circle_filled(at, 3.0, Color32::from_rgba_unmultiplied(244, 244, 242, 150));
                    }
                }
                continue;
            }
            let stroke = Stroke::new(if is_chosen { 2.0_f32 } else { 1.0 }, if is_chosen { ACCENT_TEXT } else { LIGHT });
            for l in &s.lines {
                clip.line_segment(*l, stroke);
            }
            if s.lines.is_empty() {
                clip.circle_stroke(s.bounds.center(), 6.0, stroke); // the game keeps no shape for it: only where it stands
            }
            let name = clip.layout_no_wrap(self.object_name(o), bold(13.0), if is_chosen { Color32::WHITE } else { INK });
            let corner = pos2(s.bounds.left().max(rect.left() + 2.0), (s.bounds.top() - name.size().y - 8.0).max(rect.top() + 2.0));
            let tag = Rect::from_min_size(corner, name.size() + vec2(12.0, 6.0));
            clip.rect_filled(tag, 0.0, if is_chosen { ACCENT } else { LIGHT });
            clip.galley(tag.min + vec2(6.0, 3.0), name, INK);
        }
        if let Some((at, _)) = self.world.spot.and_then(on_screen) {
            clip.circle_stroke(at, 7.0, Stroke::new(2.0_f32, ACCENT_TEXT));
            clip.circle_filled(at, 2.5, LIGHT);
        }
        let rate = clip.layout_no_wrap(format!("{} × {} · {} {} · {} {}", self.world.size.x, self.world.size.y, self.world.times.len(), self.t("кадр/с", "fps"), self.world.objects.len(), self.t("об'єктів", "objects")), FontId::proportional(12.0), MUTED);
        let corner = Rect::from_min_size(rect.right_top() + vec2(-rate.size().x - 12.0, 0.0), rate.size() + vec2(12.0, 6.0));
        clip.rect_filled(corner, 0.0, Color32::from_rgba_unmultiplied(8, 8, 10, 170));
        clip.galley(corner.min + vec2(6.0, 3.0), rate, MUTED);

        // the left button: a drag moves a place of the step or the chosen thing over the level it stands on
        let grab_at = |p: Pos2| -> Option<(Grab, [f32; 3], f32)> {
            if let Some((which, _, place)) = handles.iter().filter(|h| (h.1 - p).length() < 14.0).min_by(|a, b| (a.1 - p).length().total_cmp(&(b.1 - p).length())) {
                return Some((Grab::Mark(marks[0].0, *which), [place.x, place.y, place.z], place.yaw));
            }
            let s = seen.iter().find(|s| chosen == Some(s.index) && holds(s, p))?;
            let o = &self.world.objects[s.index];
            o.movable().then_some((Grab::Object(o.handle), o.at, o.yaw))
        };
        let can_grab = pointer.and_then(grab_at);
        if response.drag_started_by(egui::PointerButton::Primary) && !self.world.looking {
            let from = ui.input(|i| i.pointer.press_origin()).filter(|p| rect.contains(*p));
            if let Some((p, (what, at, yaw))) = from.and_then(|p| Some((p, grab_at(p)?))) {
                if let Some(floor) = view::on_level(&proj, back(p), at[1], at) {
                    // York's own drag: the game's camera follows him, so it is held where it is until he is let go
                    let york = matches!(what, Grab::Object(h) if self.world.objects.iter().any(|o| o.handle == h && o.kind == 1));
                    let held = self.world.view.as_ref().filter(|v| york && v.state() & view::FREE == 0).map(|v| {
                        let before = v.state() & (view::FROZEN | view::NO_HUD);
                        v.set_flags(before | view::FREE | view::QUIET);
                        before
                    });
                    self.world.drag = Some(Drag { what, level: at[1], offset: [at[0] - floor[0], at[2] - floor[2]], yaw, last: at, went: false, held });
                }
            }
        }
        let held = response.dragged_by(egui::PointerButton::Primary);
        let mut moved_mark = None;
        if let (Some(d), Some(p), true) = (&mut self.world.drag, response.interact_pointer_pos(), held) {
            if let Some(floor) = view::on_level(&proj, back(p), d.level, d.last) {
                let at = [floor[0] + d.offset[0], d.level, floor[2] + d.offset[1]];
                if at != d.last {
                    d.last = at;
                    d.went = true;
                    match d.what {
                        Grab::Object(handle) => self.world.wish = Some((view::DRAG, handle, at, d.yaw)),
                        Grab::Mark(step, which) => moved_mark = Some((step, which, at)),
                    }
                }
            }
        }
        if let Some((step, which, at)) = moved_mark.filter(|m| m.0 < self.quest.steps.len()) {
            let s = &mut self.quest.steps[step];
            let place = match which {
                0 => s.character_at.as_mut(),
                1 => Some(&mut s.target),
                _ => s.teleport.as_mut(),
            };
            if let Some(place) = place {
                (place.x, place.z) = (at[0], at[2]);
            }
        }
        if !held {
            if let Some(d) = self.world.end_drag().filter(|d| d.went) {
                if let Grab::Object(handle) = d.what {
                    self.world.wish = Some((view::PLACE, handle, d.last, d.yaw)); // the game lays it down here
                }
            }
        }
        if self.world.drag.is_some() {
            ui.ctx().set_cursor_icon(egui::CursorIcon::Grabbing);
        } else if can_grab.is_some() {
            ui.ctx().set_cursor_icon(egui::CursorIcon::Grab);
        }

        if response.clicked() {
            let found = under.map(|i| self.world.objects[i].handle);
            let near = self.world.objects.iter().find(|o| o.kind == 1).map(|o| o.at);
            let spot = match (found, response.interact_pointer_pos().filter(|p| rect.contains(*p)), near) {
                (None, Some(p), Some(york)) => view::on_level(&proj, back(p), york[1], york),
                _ => None,
            };
            self.world.chosen = found;
            self.world.spot = spot;
            self.world.fields = None;
        }
    }

    /// Why there is no moving picture, in plain words; nothing when all is well.
    fn picture_trouble(&self) -> Option<String> {
        let late = self.world.came.elapsed() > Duration::from_secs(2);
        let text = if self.game.is_none() && self.world.view.is_none() {
            self.t("Гру не знайдено. Запустіть гру, відкрийте F10 → Інструменти → редактор квестів → «Відкрити DPQuest Studio», і тут з'явиться її кадр.", "No game was found. Start the game, open F10 → Tools → quest editor → \"Open DPQuest Studio\", and its picture appears here.")
        } else if self.world.view.is_none() {
            if self.world.asked.is_some_and(|t| t.elapsed() < Duration::from_secs(2)) {
                self.t("Прошу в гри кадр…", "Asking the game for its picture…")
            } else {
                self.t("Гра не дає кадру. Потрібна та сама версія мода, що й студія.", "The game gives no picture. The mod has to be of the same version as the Studio.")
            }
        } else if late && self.world.view.as_ref().is_some_and(|v| v.failures() > 20) {
            self.t("Відеокарта не віддала кадр. Надішліть, будь ласка, ufx.log.", "The video card did not give the picture. Please send ufx.log.")
        } else if late {
            self.t("Гра не малює: її згорнуто або вона на весь екран. Увімкніть «Режим без рамки» (F10 → Графіка → Екран) і не згортайте гру, а перейдіть сюди через Alt+Tab.", "The game does not draw: it is minimised or in full screen. Switch on \"Borderless window\" (F10 → Graphics → Screen) and switch here with Alt+Tab instead of minimising it.")
        } else {
            return None;
        };
        Some(text.to_string())
    }

    fn game_fly(&mut self, ui: &mut egui::Ui, response: &egui::Response, in_game: bool) {
        let Some(v) = &mut self.world.view else { return };
        let right = ui.input(|i| i.pointer.secondary_down());
        if !right || !in_game {
            self.world.looking = false;
        } else if response.is_pointer_button_down_on() && !self.world.looking {
            self.world.looking = true;
            let held = self.world.drag.as_mut().and_then(|d| d.held.take()); // a camera held for a drag is the user's from now on
            if v.state() & view::FREE == 0 || held.is_some() {
                v.set_flags((v.state() & (view::FROZEN | view::NO_HUD)) | view::FREE); // as in other engines: the button in the picture takes the camera
            }
        }
        let looking = self.world.looking;
        // the keys fly while the picture has the mouse and nobody types
        let keys_here = in_game && v.state() & view::FREE != 0 && (looking || (response.hovered() && !ui.ctx().wants_keyboard_input()));
        let (mut look, mut keys) = ([0.0, 0.0], 0);
        ui.input(|i| {
            if looking {
                // the mouse's own steps: they go on where the pointer stops at the edge of the screen
                let raw = i.events.iter().filter_map(|e| if let egui::Event::MouseMoved(d) = e { Some(*d) } else { None }).fold(Vec2::ZERO, |a, d| a + d);
                let moved = if raw != Vec2::ZERO { raw } else { i.pointer.delta() };
                look = [moved.x, moved.y];
            }
            if keys_here && !i.modifiers.ctrl {
                for (key, bit) in [(egui::Key::W, view::FORWARD), (egui::Key::S, view::BACK), (egui::Key::A, view::LEFT), (egui::Key::D, view::RIGHT), (egui::Key::E, view::UP), (egui::Key::Q, view::DOWN)] {
                    if i.key_down(key) {
                        keys |= bit;
                    }
                }
                if i.modifiers.shift {
                    keys |= view::FAST;
                }
                if i.modifiers.alt {
                    keys |= view::SLOW;
                }
            }
        });
        let wheel = ui.input(|i| i.smooth_scroll_delta.y);
        if response.hovered() && wheel != 0.0 {
            self.world.speed = (self.world.speed as f32 * (wheel * 0.003).exp()).round().clamp(10.0, 1000.0) as u32;
        }
        v.steer(look, keys, self.world.speed);
        if looking {
            ui.ctx().set_cursor_icon(egui::CursorIcon::None);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn world() -> GameView {
        let block = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/block.bin");
        GameView { view: View::from_file(&block), ..GameView::new() }
    }
    fn drag(held: Option<u32>) -> Option<Drag> {
        Some(Drag { what: Grab::Object(0x30004), level: 0.0, offset: [0.0; 2], yaw: 0.0, last: [0.0; 3], went: true, held })
    }

    #[test]
    fn a_held_camera_goes_back_when_the_drag_ends() {
        let mut w = world();
        let (_, command) = w.view.as_ref().unwrap().sent();
        w.view.as_ref().unwrap().set_flags(view::FREE | view::QUIET);
        w.drag = drag(Some(view::NO_HUD));
        assert!(w.end_drag().is_some_and(|d| d.went));
        assert_eq!(w.view.as_ref().unwrap().sent(), (view::NO_HUD, command + 2)); // as it was before the drag
        assert!(w.end_drag().is_none());
        assert_eq!(w.view.as_ref().unwrap().sent().1, command + 2); // nothing is sent twice

        // a camera that was free already is nobody's to give back
        w.view.as_ref().unwrap().set_flags(view::FREE | view::FROZEN);
        w.drag = drag(None);
        w.end_drag();
        assert_eq!(w.view.as_ref().unwrap().sent(), (view::FREE | view::FROZEN, command + 3));
    }

    #[test]
    fn the_worlds_kinds_in_order() {
        // York, the people, the cars, doors, items, buildings, the rest, and the animals and birds last
        let order = [1, 2, 4, 0x13, 3, 6, 0x53, 9, 0x47, 0x14, 0x33, 0x28, 0x4B, 5, 7];
        assert!(order.windows(2).all(|p| kind_rank(p[0]) < kind_rank(p[1])));
        assert_eq!(kind_rank(3), kind_rank(8));
        assert!([0x48, 0x70, 0xBA, 0xFF].iter().all(|k| kind_rank(*k) == 12));
    }
}
