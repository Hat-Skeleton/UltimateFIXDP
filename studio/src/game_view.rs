//! The page "Game": the game's own picture in the middle of the window. The right mouse button and WASD fly the camera, a click
//! chooses a character or a place on the floor, and the quest's step takes it over.

use crate::view::{self, View};
use crate::*;

pub struct GameView {
    view: Option<View>,
    asked: Option<Instant>,
    picture: Option<egui::TextureHandle>,
    size: Vec2,
    proj: [f32; 16],
    objects: Vec<view::Object>,
    chosen: Option<(u32, String)>,
    spot: Option<[f32; 3]>,
    speed: u32,
    looking: bool,
    demo: bool,
    came: Instant,
    times: std::collections::VecDeque<Instant>,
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
        *self = GameView { speed: self.speed, ..GameView::new() };
    }
    /// The window's look without the game: a filled block from a file.
    #[cfg(not(windows))]
    pub fn demo(&mut self, block: &std::path::Path) {
        self.view = View::from_file(block);
        self.demo = true;
        self.chosen = Some((4, "Emily".into()));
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
        if !view.in_game() {
            self.chosen = None;
            self.spot = None;
        }
    }
}

const HEAD: f32 = 18.0; // world units from the feet to above the head: York is about 17 tall

impl Studio {
    fn kind_name(&self, kind: u32) -> &'static str {
        match kind {
            1 => self.t("гравець", "the player"),
            2 => self.t("житель", "resident"),
            3 => self.t("ворог", "enemy"),
            4 => self.t("перехожий", "passer-by"),
            5 | 6 => self.t("тварина", "animal"),
            7 => self.t("птах", "bird"),
            9 => self.t("машина", "car"),
            _ => self.t("об'єкт", "object"),
        }
    }
    fn object_name(&self, o: &view::Object) -> String {
        match o.kind {
            1 | 2 => o.name.clone(),
            k => format!("{} {}", self.kind_name(k), o.slot),
        }
    }

    pub fn page_tabs(&mut self, ui: &mut egui::Ui) {
        for (i, name) in [self.t("Гра", "Game"), self.t("Граф квесту", "Quest graph")].into_iter().enumerate() {
            let chosen = self.page == i;
            let text = RichText::new(name).font(bold(14.0)).color(if chosen { INK } else { TEXT });
            if ui.add(egui::Button::new(text).fill(if chosen { LIGHT } else { BUTTON }).stroke(Stroke::NONE).min_size(vec2(0.0, 30.0))).clicked() {
                self.page = i;
            }
        }
    }

    pub fn game_page(&mut self, ctx: &egui::Context) {
        if self.game.is_some() && self.world.view.is_none() && self.world.asked.is_none_or(|t| t.elapsed() > Duration::from_secs(3)) {
            self.world.asked = Some(Instant::now());
            let _ = self.to_game.send(Request::View);
        }
        self.world.take(ctx);
        egui::TopBottomPanel::top("game_tools").exact_height(46.0).frame(egui::Frame::new().fill(PANEL).inner_margin(egui::Margin::symmetric(12, 0)).stroke(Stroke::new(1.0_f32, HAIR))).show(ctx, |ui| self.game_tools(ui));
        egui::TopBottomPanel::bottom("game_chosen").exact_height(76.0).frame(egui::Frame::new().fill(PANEL).inner_margin(egui::Margin::symmetric(12, 8)).stroke(Stroke::new(1.0_f32, HAIR))).show(ctx, |ui| self.game_chosen(ui));
        egui::CentralPanel::default().frame(egui::Frame::new().fill(BG)).show(ctx, |ui| self.game_picture(ui));
        if self.world.view.is_some() {
            ctx.request_repaint_after(Duration::from_millis(15));
        }
    }

    fn game_tools(&mut self, ui: &mut egui::Ui) {
        ui.horizontal_centered(|ui| {
            self.page_tabs(ui);
            ui.add_space(12.0);
            let state = self.world.view.as_ref().map(|v| v.state()).unwrap_or(0);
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
        });
    }

    fn game_chosen(&mut self, ui: &mut egui::Ui) {
        let step = self.selected.filter(|&i| i < self.quest.steps.len());
        let york = self.world.objects.iter().find(|o| o.kind == 1).map(|o| o.at);
        // from a place to York, so that a character put there looks at him
        let facing = |p: [f32; 3]| york.map(|y| (y[0] - p[0]).atan2(y[2] - p[2])).unwrap_or(0.0);
        let object = self.world.chosen.as_ref().and_then(|(slot, name)| self.world.objects.iter().find(|o| o.slot == *slot && o.name == *name)).cloned();
        let place = object.as_ref().map(|o| Place { x: o.at[0], y: o.at[1], z: o.at[2], yaw: o.yaw }).or(self.world.spot.map(|p| Place { x: p[0], y: p[1], z: p[2], yaw: facing(p) }));
        let Some(place) = place else {
            ui.label(RichText::new(self.t("Тримайте праву кнопку миші й літайте: WASD, вище E, нижче Q, швидше Shift, коліщатко міняє швидкість. Esc повертає камеру Йорку.", "Hold the right mouse button and fly: WASD, up E, down Q, faster Shift, the wheel changes the speed. Esc gives the camera back.")).color(MUTED));
            ui.label(RichText::new(self.t("Лівий клік вибирає персонажа або місце на підлозі.", "A left click chooses a character or a place on the floor.")).color(MUTED));
            return;
        };
        let what = match &object {
            Some(o) if o.kind == 2 && o.resident > 0 => format!("{} · {} {}", o.name, self.kind_name(o.kind), o.resident),
            Some(o) => self.object_name(o),
            None => self.t("Місце на підлозі", "A place on the floor").to_string(),
        };
        ui.horizontal(|ui| {
            ui.label(RichText::new(what).font(bold(15.0)).color(LIGHT));
            ui.label(RichText::new(format!("{:.1}  {:.1}  {:.1}", place.x, place.y, place.z)).color(MUTED));
        });
        ui.horizontal(|ui| {
            let Some(i) = step else {
                ui.label(RichText::new(self.t("Виберіть крок зліва, щоб узяти це в квест.", "Choose a step at the left to take this into the quest.")).color(FAINT));
                return;
            };
            ui.label(RichText::new(format!("{} {}:", self.t("Крок", "Step"), i + 1)).color(FAINT));
            let kind = self.quest.steps[i].kind;
            let mut done = None;
            if kind.has_character() {
                if let Some(o) = object.as_ref().filter(|o| o.resident > 0) {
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
        });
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
            return;
        }

        let clip = ui.painter_at(rect);
        let on_screen = |p: [f32; 3]| view::project(&self.world.proj, p).map(|(at, depth)| (rect.min + vec2(at[0] * rect.width(), at[1] * rect.height()), depth));
        let pointer = response.hover_pos().filter(|p| rect.contains(*p) && !self.world.looking);
        // the nearest character whose upright box is under the pointer
        let mut under: Option<(f32, &view::Object, Rect)> = None;
        let mut boxes = Vec::new();
        for o in &self.world.objects {
            let (Some((feet, depth)), Some((head, _))) = (on_screen(o.at), on_screen([o.at[0], o.at[1] + HEAD, o.at[2]])) else { continue };
            if depth > 3000.0 {
                continue;
            }
            let half = ((feet.y - head.y).abs() * 0.22).max(5.0);
            let body = Rect::from_min_max(pos2(feet.x.min(head.x) - half, head.y.min(feet.y)), pos2(feet.x.max(head.x) + half, head.y.max(feet.y)));
            if pointer.is_some_and(|p| body.expand(3.0).contains(p)) && under.as_ref().is_none_or(|u| depth < u.0) {
                under = Some((depth, o, body));
            }
            boxes.push((o, body));
        }
        for (o, body) in &boxes {
            let chosen = self.world.chosen.as_ref().is_some_and(|c| c.0 == o.slot && c.1 == o.name);
            let hot = under.as_ref().is_some_and(|u| u.1.slot == o.slot);
            if !chosen && !hot {
                clip.circle_filled(body.center_bottom(), 3.0, Color32::from_rgba_unmultiplied(244, 244, 242, 150));
                continue;
            }
            clip.rect_stroke(*body, 0.0, Stroke::new(if chosen { 2.0_f32 } else { 1.0 }, if chosen { ACCENT_TEXT } else { LIGHT }), egui::StrokeKind::Outside);
            let name = clip.layout_no_wrap(self.object_name(o), bold(13.0), if chosen { Color32::WHITE } else { INK });
            let tag = Rect::from_min_size(body.left_top() - vec2(2.0, name.size().y + 8.0), name.size() + vec2(12.0, 6.0));
            clip.rect_filled(tag, 0.0, if chosen { ACCENT } else { LIGHT });
            clip.galley(tag.min + vec2(6.0, 3.0), name, INK);
        }
        if let Some((at, _)) = self.world.spot.and_then(on_screen) {
            clip.circle_stroke(at, 7.0, Stroke::new(2.0_f32, ACCENT_TEXT));
            clip.circle_filled(at, 2.5, LIGHT);
        }
        let rate = clip.layout_no_wrap(format!("{} × {} · {} {}", self.world.size.x, self.world.size.y, self.world.times.len(), self.t("кадр/с", "fps")), FontId::proportional(12.0), MUTED);
        let corner = Rect::from_min_size(rect.right_top() + vec2(-rate.size().x - 12.0, 0.0), rate.size() + vec2(12.0, 6.0));
        clip.rect_filled(corner, 0.0, Color32::from_rgba_unmultiplied(8, 8, 10, 170));
        clip.galley(corner.min + vec2(6.0, 3.0), rate, MUTED);
        if response.clicked() {
            let found = under.map(|u| (u.1.slot, u.1.name.clone()));
            let near = self.world.objects.iter().find(|o| o.kind == 1).map(|o| o.at);
            let spot = match (&found, response.interact_pointer_pos().filter(|p| rect.contains(*p)), near) {
                (None, Some(p), Some(york)) => view::on_level(&self.world.proj, [(p.x - rect.left()) / rect.width(), (p.y - rect.top()) / rect.height()], york[1], york),
                _ => None,
            };
            self.world.chosen = found;
            self.world.spot = spot;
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
            if v.state() & view::FREE == 0 {
                v.set_flags(v.state() | view::FREE); // as in other engines: the button in the picture takes the camera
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
