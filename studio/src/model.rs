//! A quest and its two forms on disk: `.dpquest` (JSON, what this program opens and saves) and the `missionN.ini` text the
//! mod's quest runner reads. A quest is data only: steps, texts, numbers.

use serde::{Deserialize, Serialize};

pub const MAX_STEPS: usize = 16;

/// What a step is. The numbers are the runner's `Kind`.
#[derive(Clone, Copy, PartialEq, Eq, Debug, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Talk,
    Line,
    Reach,
    Wait,
    Fish,
    Darts,
    HaveItem,
    HaveMoney,
    Drive,
    Defeat,
    Scene,
}

impl Kind {
    pub fn number(self) -> i32 {
        match self {
            Kind::Talk => 0,
            Kind::Line => 1,
            Kind::Reach => 2,
            Kind::Wait => 3,
            Kind::Fish => 4,
            Kind::Darts => 5,
            Kind::HaveItem => 6,
            Kind::HaveMoney => 7,
            Kind::Drive => 8,
            Kind::Defeat => 9,
            Kind::Scene => 10,
        }
    }
    pub fn from_number(n: i32) -> Kind {
        match n {
            1 => Kind::Line,
            2 => Kind::Reach,
            3 => Kind::Wait,
            4 => Kind::Fish,
            5 => Kind::Darts,
            6 => Kind::HaveItem,
            7 => Kind::HaveMoney,
            8 => Kind::Drive,
            9 => Kind::Defeat,
            10 => Kind::Scene,
            _ => Kind::Talk,
        }
    }
    pub fn has_character(self) -> bool {
        matches!(self, Kind::Talk | Kind::Line)
    }
    /// The kinds a limit of time makes sense for.
    pub fn timed(self) -> bool {
        !self.has_character() && self != Kind::Scene
    }
    /// A goal with a number: catches, points, things, dollars, enemies.
    pub fn counts(self) -> bool {
        matches!(self, Kind::Fish | Kind::Darts | Kind::HaveItem | Kind::HaveMoney | Kind::Defeat)
    }
}

/// A place in the game's world, in world units, and a heading in radians.
#[derive(Clone, Copy, PartialEq, Debug, Default, Serialize, Deserialize)]
pub struct Place {
    pub x: f32,
    pub y: f32,
    pub z: f32,
    #[serde(default)]
    pub yaw: f32,
}

/// The game's own sounds: only their numbers go into a quest (the numbers of the game's tables SND_SE and SND_BGM).
pub const EFFECTS: i32 = 1031;
pub const MUSIC: i32 = 92;

/// A number of an effect as it may stand in a quest, or none.
pub fn effect_ok(n: Option<i32>) -> Option<i32> {
    n.filter(|n| (0..EFFECTS).contains(n))
}
pub fn music_ok(n: Option<i32>) -> Option<i32> {
    n.filter(|n| (0..MUSIC).contains(n))
}

/// What an effect belongs to, by the first letters of the name the game's table gives it: the key, the Ukrainian and the English word.
pub const SOUND_GROUPS: [(&str, &str, &str); 12] = [
    ("plse", "Йорк", "York"),
    ("bgse", "довкілля", "ambience"),
    ("gmse", "меню й підказки", "menus and prompts"),
    ("obse", "речі", "things"),
    ("dese", "пошук слідів", "detecting"),
    ("npse", "мешканці", "residents"),
    ("rcse", "вороги", "enemies"),
    ("bose", "важкі вороги", "heavy enemies"),
    ("stse", "місця сюжету", "places in the story"),
    ("dgse", "собака", "the dog"),
    ("omvo", "короткі вигуки", "short cries"),
    ("", "інше", "other"),
];

/// The group of a name: its place in `SOUND_GROUPS` (the last one for a name of no known kind).
pub fn sound_group(name: &str) -> usize {
    let head = name.get(..4).unwrap_or("").to_ascii_lowercase();
    let key = match head.as_str() {
        "beep" => "gmse",
        "shse" | "shvo" => "rcse",
        other => other,
    };
    SOUND_GROUPS.iter().position(|g| g.0 == key && !key.is_empty()).unwrap_or(SOUND_GROUPS.len() - 1)
}

/// Does a row of the game's sounds fit what was typed: a part of its name in any case, or its whole number. Nothing typed fits all.
pub fn sound_fits(query: &str, id: i32, name: &str) -> bool {
    let query = query.trim().to_ascii_lowercase();
    query.is_empty() || name.to_ascii_lowercase().contains(&query) || id.to_string() == query
}

/// The row the arrows come to in a list of `count` rows: `step` is +1 (down) or -1 (up) from the chosen row `at`. With no row
/// chosen the first one (down) or the last (up); at an end the list does not go round. None = nothing to do.
pub fn sound_walk(at: Option<usize>, step: i32, count: usize) -> Option<usize> {
    if step == 0 || count == 0 {
        return None;
    }
    Some(match at {
        None if step > 0 => 0,
        None => count - 1,
        Some(i) if step > 0 => (i + 1).min(count - 1),
        Some(i) => i.saturating_sub(1),
    })
}

pub const MAX_SHOTS: usize = 8; // in one scene
pub const MAX_ALL_SHOTS: usize = 48; // in a quest

/// One shot of a scene: the camera, how long, who moves, what is said. The mod makes the game's own script of it.
#[derive(Clone, PartialEq, Debug, Default, Serialize, Deserialize)]
pub struct Shot {
    #[serde(default)]
    pub camera: Place,
    #[serde(default)]
    pub target: Place,
    /// The angle of view, thousandths of a radian.
    #[serde(default)]
    pub fov: i32,
    /// 1: the camera and the target are counted from York as the scene begins: x to the side, y up, z ahead of him.
    #[serde(default)]
    pub relative: i32,
    /// Tenths of a second the camera takes to come here from the shot before; 0 = a cut.
    #[serde(default, rename = "move")]
    pub glide: i32,
    /// Tenths of a second the shot lasts at least.
    #[serde(default)]
    pub hold: i32,
    /// Whose motion: 0 nobody, 1 York, 2 the character.
    #[serde(default)]
    pub who: i32,
    #[serde(default)]
    pub motion_set: i32,
    #[serde(default)]
    pub motion: i32,
    #[serde(default)]
    pub line: String,
    /// The game's own effect heard as the shot begins: its number (0..=1030).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub sound: Option<i32>,
}

fn six() -> i32 {
    6
}
fn one() -> i32 {
    1
}
fn fifteen() -> i32 {
    15
}
fn minus_one() -> i32 {
    -1
}

#[derive(Clone, PartialEq, Debug, Serialize, Deserialize)]
pub struct Step {
    pub kind: Kind,
    #[serde(default)]
    pub title: String,
    // the character of a talk or a line
    #[serde(default = "six")]
    pub resident: i32,
    /// None: the character appears in front of York.
    #[serde(default)]
    pub character_at: Option<Place>,
    /// 1: no character is put anywhere, the player talks to the resident himself, wherever his day has taken him.
    #[serde(default)]
    pub own: i32,
    #[serde(default = "one")]
    pub motion_set: i32,
    #[serde(default)]
    pub motion: i32,
    #[serde(default)]
    pub line: String,
    #[serde(default)]
    pub question: String,
    #[serde(default)]
    pub yes: String,
    #[serde(default)]
    pub no: String,
    #[serde(default)]
    pub after_yes: String,
    #[serde(default)]
    pub after_no: String,
    // reach a place
    #[serde(default)]
    pub target: Place,
    #[serde(default = "fifteen")]
    pub radius: i32,
    #[serde(default = "minus_one")]
    pub zone: i32,
    // wait for an hour
    #[serde(default)]
    pub hour: i32,
    // a goal: which thing (fish: 0 any fish, 1 any catch, 117..=119 that one), how many, whether it is taken away
    #[serde(default)]
    pub goal_item: i32,
    #[serde(default = "one")]
    pub goal_count: i32,
    #[serde(default)]
    pub take: i32,
    /// Seconds the step gives, 0 = no limit. When they are over the quest goes to `next_no`, or fails when that is -1.
    #[serde(default)]
    pub limit: i32,
    /// The shots of a scene (`resident` 0 = only York is in it).
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub shots: Vec<Shot>,
    // when the step begins
    #[serde(default)]
    pub teleport: Option<Place>,
    #[serde(default = "minus_one")]
    pub set_hour: i32,
    #[serde(default)]
    pub weather: i32,
    #[serde(default)]
    pub car: i32,
    #[serde(default)]
    pub car_place: i32,
    #[serde(default)]
    pub car_at: Place,
    /// The game's own effect heard once when the step begins: its number (0..=1030).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub sound: Option<i32>,
    /// The game's own music from this step on (0..=91), until the quest is over or stopped.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub music: Option<i32>,
    // when it is done
    #[serde(default)]
    pub give_item: i32,
    #[serde(default = "one")]
    pub give_count: i32,
    #[serde(default)]
    pub money: i32,
    /// 0 = the following step, -1 = the quest ends, N = step N (1-based).
    #[serde(default)]
    pub next_yes: i32,
    #[serde(default)]
    pub next_no: i32,
    /// Where the block stands on the canvas of this program; the game does not read it.
    #[serde(default)]
    pub node: [f32; 2],
}

impl Shot {
    /// Counts both points from York (`to`), or from York back in the world.
    pub fn from_york(&mut self, york: Place, to: bool) {
        let (sn, cs) = york.yaw.sin_cos();
        for p in [&mut self.camera, &mut self.target] {
            if to {
                let (x, z) = (p.x - york.x, p.z - york.z);
                *p = Place { x: x * cs - z * sn, y: p.y - york.y, z: x * sn + z * cs, yaw: 0.0 };
            } else {
                *p = Place { x: york.x + p.x * cs + p.z * sn, y: p.y + york.y, z: york.z - p.x * sn + p.z * cs, yaw: 0.0 };
            }
        }
        self.relative = to as i32;
    }
}

impl Step {
    /// Whether the step has a second way out: the second answer, or the time running out.
    pub fn branches(&self) -> bool {
        self.kind == Kind::Talk || (self.kind.timed() && self.limit > 0)
    }
    pub fn new(kind: Kind) -> Step {
        Step {
            kind,
            title: String::new(),
            resident: if kind == Kind::Scene { 0 } else { 6 },
            character_at: None,
            own: 0,
            motion_set: 1,
            motion: 0,
            line: String::new(),
            question: String::new(),
            yes: String::new(),
            no: String::new(),
            after_yes: String::new(),
            after_no: String::new(),
            target: Place::default(),
            radius: 15,
            zone: -1,
            hour: 12,
            goal_item: if kind == Kind::HaveItem { 100 } else { 0 },
            goal_count: match kind {
                Kind::Darts => 500,
                Kind::HaveMoney => 100,
                _ => 1,
            },
            take: 0,
            limit: 0,
            shots: Vec::new(),
            teleport: None,
            set_hour: -1,
            weather: 0,
            car: 0,
            car_place: 0,
            car_at: Place::default(),
            sound: None,
            music: None,
            give_item: 0,
            give_count: 1,
            money: 0,
            next_yes: 0,
            next_no: if kind.has_character() { 0 } else { -1 },
            node: [0.0, 0.0],
        }
    }
}

#[derive(Clone, PartialEq, Debug, Serialize, Deserialize)]
pub struct Quest {
    /// Always "dpquest".
    pub format: String,
    pub version: u32,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub author: String,
    #[serde(default)]
    pub banner: String,
    #[serde(default)]
    pub end_text: String,
    pub steps: Vec<Step>,
}

impl Default for Quest {
    fn default() -> Quest {
        let mut talk = Step::new(Kind::Talk);
        talk.node = [60.0, 80.0];
        Quest { format: "dpquest".into(), version: 1, name: String::new(), author: String::new(), banner: String::new(), end_text: String::new(), steps: vec![talk] }
    }
}

/// A fault that keeps a quest from running, or a remark. `step` is 0-based.
#[derive(Clone, PartialEq, Debug)]
pub struct Problem {
    pub step: Option<usize>,
    pub error: bool,
    pub uk: String,
    pub en: String,
}

fn thousandths(v: f32) -> i32 {
    (v * 1000.0).round() as i32
}
fn one_line(s: &str) -> String {
    s.replace(['\r', '\n'], " ").trim().to_string()
}

impl Quest {
    pub fn from_json(text: &str) -> Result<Quest, String> {
        let text = text.trim_start_matches('\u{feff}');
        let quest: Quest = serde_json::from_str(text).map_err(|e| e.to_string())?;
        if quest.format != "dpquest" {
            return Err("not a dpquest file".into());
        }
        if quest.version != 1 {
            return Err(format!("made by a newer version of the format ({})", quest.version));
        }
        if quest.steps.len() > MAX_STEPS {
            return Err(format!("more than {MAX_STEPS} steps"));
        }
        Ok(quest)
    }

    pub fn to_json(&self) -> String {
        serde_json::to_string_pretty(self).unwrap_or_default() + "\n"
    }

    /// Where step `index` (0-based) leads: the 0-based step, or None when the quest ends there.
    pub fn target_of(&self, index: usize, yes: bool) -> Option<usize> {
        let step = &self.steps[index];
        let next = if yes { step.next_yes } else { step.next_no };
        match next {
            0 => (index + 1 < self.steps.len()).then_some(index + 1),
            n if n > 0 && (n as usize) <= self.steps.len() => Some(n as usize - 1),
            _ => None,
        }
    }

    pub fn problems(&self) -> Vec<Problem> {
        let mut out = Vec::new();
        let mut add = |step: Option<usize>, error: bool, uk: &str, en: &str| out.push(Problem { step, error, uk: uk.into(), en: en.into() });
        if self.steps.is_empty() {
            add(None, true, "У квесті немає жодного кроку.", "The quest has no steps.");
        }
        if self.name.trim().is_empty() {
            add(None, false, "Квест без назви.", "The quest has no name.");
        }
        for (i, s) in self.steps.iter().enumerate() {
            let at = Some(i);
            match s.kind {
                Kind::Talk => {
                    if s.question.trim().is_empty() {
                        add(at, true, "Розмова без запитання.", "A talk without a question.");
                    }
                    if !(1..=49).contains(&s.resident) {
                        add(at, true, "Персонаж: номер від 1 до 49.", "Character: a number from 1 to 49.");
                    }
                }
                Kind::Line => {
                    if s.line.trim().is_empty() {
                        add(at, true, "Репліка без тексту.", "A line without text.");
                    }
                    if !(1..=49).contains(&s.resident) {
                        add(at, true, "Персонаж: номер від 1 до 49.", "Character: a number from 1 to 49.");
                    }
                }
                Kind::Reach => {
                    if s.target == Place::default() {
                        add(at, true, "Місце не задано: візьміть його з гри.", "No place set: take it from the game.");
                    }
                    if s.radius < 1 {
                        add(at, true, "Радіус має бути більший за нуль.", "The radius must be above zero.");
                    }
                }
                Kind::Wait => {
                    if !(0..=23).contains(&s.hour) {
                        add(at, true, "Година від 0 до 23.", "An hour from 0 to 23.");
                    }
                }
                Kind::HaveItem => {
                    if !(1..=365).contains(&s.goal_item) {
                        add(at, true, "Предмет: номер від 1 до 365.", "Item: a number from 1 to 365.");
                    } else if s.goal_item <= 66 && s.take != 0 {
                        add(at, false, "Зброю квест не забирає, вона лишиться в гравця.", "A quest takes no weapons away, the player keeps it.");
                    }
                }
                Kind::Scene => {
                    if s.shots.is_empty() {
                        add(at, true, "У заставці немає жодного кадру.", "The scene has no shots.");
                    }
                    if s.shots.len() > MAX_SHOTS {
                        add(at, true, "У заставці більше 8 кадрів: зайві гра не покаже.", "More than 8 shots in a scene: the game does not show the rest.");
                    }
                    if s.resident == 0 && s.shots.iter().any(|h| h.who == 2) {
                        add(at, false, "У кадрі рухається персонаж, а його не вибрано.", "A shot moves the character, and none is chosen.");
                    }
                    if s.shots.iter().any(|h| h.line.chars().count() > 159) {
                        add(at, true, "Репліка в кадрі довша за 159 знаків.", "A shot's line is longer than 159 characters.");
                    }
                    if s.shots.iter().any(|h| h.sound.is_some() && effect_ok(h.sound).is_none()) {
                        add(at, true, "Звук кадру: номер від 0 до 1030.", "A shot's sound: a number from 0 to 1030.");
                    }
                }
                Kind::Fish | Kind::Darts | Kind::HaveMoney | Kind::Drive | Kind::Defeat => {}
            }
            for (text, cap) in [(&s.title, 95), (&s.line, 199), (&s.question, 199), (&s.yes, 39), (&s.no, 39), (&s.after_yes, 199), (&s.after_no, 199)] {
                if text.chars().count() > cap {
                    add(at, true, &format!("Текст довший за {cap} знаків: гра його обріже."), &format!("A text longer than {cap} characters: the game cuts it."));
                }
            }
            if s.sound.is_some() && effect_ok(s.sound).is_none() {
                add(at, true, "Звук: номер від 0 до 1030.", "Sound: a number from 0 to 1030.");
            }
            if s.music.is_some() && music_ok(s.music).is_none() {
                add(at, true, "Музика: номер від 0 до 91.", "Music: a number from 0 to 91.");
            }
            for next in [s.next_yes, s.next_no] {
                if next > self.steps.len() as i32 || next < -1 {
                    add(at, true, "Перехід веде на крок, якого немає.", "A link leads to a step that does not exist.");
                }
            }
        }
        // steps nothing leads to
        let mut reached = vec![false; self.steps.len()];
        let mut stack = if self.steps.is_empty() { vec![] } else { vec![0usize] };
        while let Some(i) = stack.pop() {
            if std::mem::replace(&mut reached[i], true) {
                continue;
            }
            stack.extend(self.target_of(i, true));
            if self.steps[i].branches() {
                stack.extend(self.target_of(i, false));
            }
        }
        for (i, r) in reached.iter().enumerate() {
            if !r {
                out.push(Problem { step: Some(i), error: false, uk: "До цього кроку нічого не веде.".into(), en: "Nothing leads to this step.".into() });
            }
        }
        out
    }

    /// The text of `missionN.ini`, as the mod's runner reads it.
    pub fn to_ini(&self) -> String {
        let mut t = String::from("\u{feff}; Made by DPQuest Studio. Edit the .dpquest file, not this one.\r\n[Mission]\r\n");
        let put = |t: &mut String, key: &str, value: String| {
            t.push_str(key);
            t.push('=');
            t.push_str(&value);
            t.push_str("\r\n");
        };
        put(&mut t, "Name", one_line(&self.name));
        put(&mut t, "Author", one_line(&self.author));
        put(&mut t, "Banner", one_line(&self.banner));
        put(&mut t, "EndText", one_line(&self.end_text));
        put(&mut t, "Steps", self.steps.len().min(MAX_STEPS).to_string());
        for (i, s) in self.steps.iter().take(MAX_STEPS).enumerate() {
            t.push_str(&format!("\r\n[Step{}]\r\n", i + 1));
            put(&mut t, "Kind", s.kind.number().to_string());
            put(&mut t, "Title", one_line(&s.title));
            if s.kind.has_character() || s.kind == Kind::Scene {
                put(&mut t, "Resident", s.resident.to_string());
                put(&mut t, "Placed", (if s.own != 0 { 2 } else { s.character_at.is_some() as i32 }).to_string());
                if let Some(p) = s.character_at.filter(|_| s.own == 0) {
                    for (key, v) in [("X", p.x), ("Y", p.y), ("Z", p.z), ("Yaw", p.yaw)] {
                        put(&mut t, key, thousandths(v).to_string());
                    }
                }
                put(&mut t, "MotionSet", s.motion_set.to_string());
                put(&mut t, "Motion", s.motion.to_string());
                put(&mut t, "Line", one_line(&s.line));
            }
            if s.kind == Kind::Talk {
                for (key, v) in [("Question", &s.question), ("Yes", &s.yes), ("No", &s.no), ("AfterYes", &s.after_yes), ("AfterNo", &s.after_no)] {
                    put(&mut t, key, one_line(v));
                }
            }
            if s.kind == Kind::Reach {
                for (key, v) in [("X", s.target.x), ("Y", s.target.y), ("Z", s.target.z)] {
                    put(&mut t, key, thousandths(v).to_string());
                }
                put(&mut t, "Radius", s.radius.to_string());
                put(&mut t, "Zone", s.zone.to_string());
            }
            if s.kind == Kind::Wait {
                put(&mut t, "Hour", s.hour.to_string());
            }
            if s.kind == Kind::Fish || s.kind == Kind::HaveItem {
                put(&mut t, "GoalItem", s.goal_item.to_string());
            }
            if s.kind.counts() {
                put(&mut t, "GoalCount", s.goal_count.to_string());
            }
            if s.kind == Kind::HaveItem || s.kind == Kind::HaveMoney {
                put(&mut t, "Take", s.take.to_string());
            }
            if s.kind.timed() {
                put(&mut t, "Limit", s.limit.to_string());
            }
            put(&mut t, "Teleport", (s.teleport.is_some() as i32).to_string());
            if let Some(p) = s.teleport {
                for (key, v) in [("TX", p.x), ("TY", p.y), ("TZ", p.z), ("TYaw", p.yaw)] {
                    put(&mut t, key, thousandths(v).to_string());
                }
            }
            put(&mut t, "SetHour", s.set_hour.to_string());
            put(&mut t, "Weather", s.weather.to_string());
            put(&mut t, "Car", s.car.to_string());
            put(&mut t, "CarPlace", s.car_place.to_string());
            if s.car_place == 2 {
                for (key, v) in [("CarX", s.car_at.x), ("CarY", s.car_at.y), ("CarZ", s.car_at.z), ("CarYaw", s.car_at.yaw)] {
                    put(&mut t, key, thousandths(v).to_string());
                }
            }
            if let Some(n) = effect_ok(s.sound) {
                put(&mut t, "Sound", n.to_string());
            }
            if let Some(n) = music_ok(s.music) {
                put(&mut t, "Music", n.to_string());
            }
            put(&mut t, "GiveItem", s.give_item.to_string());
            put(&mut t, "GiveCount", s.give_count.to_string());
            put(&mut t, "Money", s.money.to_string());
            put(&mut t, "NextYes", s.next_yes.to_string());
            put(&mut t, "NextNo", s.next_no.to_string());
        }
        let scenes = self.steps.iter().take(MAX_STEPS).enumerate().filter(|(_, s)| s.kind == Kind::Scene);
        for (n, (step, h)) in scenes.flat_map(|(i, s)| s.shots.iter().take(MAX_SHOTS).map(move |h| (i + 1, h))).take(MAX_ALL_SHOTS).enumerate() {
            t.push_str(&format!("\r\n[Shot{}]\r\n", n + 1));
            put(&mut t, "Step", step.to_string());
            for (key, v) in [("X", h.camera.x), ("Y", h.camera.y), ("Z", h.camera.z), ("TX", h.target.x), ("TY", h.target.y), ("TZ", h.target.z)] {
                put(&mut t, key, thousandths(v).to_string());
            }
            for (key, v) in [("Fov", h.fov), ("Relative", h.relative), ("Move", h.glide), ("Hold", h.hold), ("Who", h.who), ("MotionSet", h.motion_set), ("Motion", h.motion)] {
                put(&mut t, key, v.to_string());
            }
            put(&mut t, "Line", one_line(&h.line));
            if let Some(n) = effect_ok(h.sound) {
                put(&mut t, "Sound", n.to_string());
            }
        }
        t
    }

    /// Reads a `missionN.ini` (UTF-8), for quests made with the older editor.
    pub fn from_ini(text: &str) -> Quest {
        let mut quest = Quest { steps: Vec::new(), ..Quest::default() };
        let mut count = 0usize;
        let mut section = String::new();
        let mut raw: Vec<std::collections::HashMap<String, String>> = Vec::new();
        let mut shots: std::collections::BTreeMap<usize, std::collections::HashMap<String, String>> = Default::default();
        for line in text.trim_start_matches('\u{feff}').lines() {
            let line = line.trim();
            if line.starts_with('[') && line.ends_with(']') {
                section = line[1..line.len() - 1].to_ascii_lowercase();
                continue;
            }
            if line.is_empty() || line.starts_with(';') {
                continue;
            }
            let Some((key, value)) = line.split_once('=') else { continue };
            let (key, value) = (key.trim().to_ascii_lowercase(), value.trim().to_string());
            if section == "mission" {
                match key.as_str() {
                    "name" => quest.name = value,
                    "author" => quest.author = value,
                    "banner" => quest.banner = value,
                    "endtext" => quest.end_text = value,
                    "steps" => count = value.parse().unwrap_or(0),
                    _ => {}
                }
            } else if let Some(n) = section.strip_prefix("shot").and_then(|n| n.parse::<usize>().ok()) {
                if (1..=MAX_ALL_SHOTS).contains(&n) {
                    shots.entry(n).or_default().insert(key, value);
                }
            } else if let Some(n) = section.strip_prefix("step").and_then(|n| n.parse::<usize>().ok()) {
                if (1..=MAX_STEPS).contains(&n) {
                    if raw.len() < n {
                        raw.resize(n, Default::default());
                    }
                    raw[n - 1].insert(key, value);
                }
            }
        }
        raw.truncate(count.clamp(0, MAX_STEPS).max(if count == 0 { raw.len() } else { 0 }));
        for (i, map) in raw.iter().enumerate() {
            let int = |key: &str, default: i32| map.get(key).and_then(|v| v.parse::<i32>().ok()).unwrap_or(default);
            let text = |key: &str| map.get(key).cloned().unwrap_or_default();
            let place = |x: &str, y: &str, z: &str, yaw: &str| Place {
                x: int(x, 0) as f32 / 1000.0,
                y: int(y, 0) as f32 / 1000.0,
                z: int(z, 0) as f32 / 1000.0,
                yaw: int(yaw, 0) as f32 / 1000.0,
            };
            let kind = Kind::from_number(int("kind", 0));
            let mut s = Step::new(kind);
            s.title = text("title");
            s.resident = int("resident", if kind == Kind::Scene { 0 } else { 6 });
            if kind.has_character() && int("placed", 0) == 2 {
                s.own = 1;
            } else if (kind.has_character() || kind == Kind::Scene) && int("placed", 0) != 0 {
                s.character_at = Some(place("x", "y", "z", "yaw"));
            }
            if kind == Kind::Reach {
                s.target = place("x", "y", "z", "");
            }
            s.motion_set = int("motionset", 1);
            s.motion = int("motion", 0);
            s.line = text("line");
            s.question = text("question");
            s.yes = text("yes");
            s.no = text("no");
            s.after_yes = text("afteryes");
            s.after_no = text("afterno");
            s.radius = int("radius", 15);
            s.zone = int("zone", -1);
            s.hour = int("hour", 0);
            s.goal_item = int("goalitem", 0);
            s.goal_count = int("goalcount", 1);
            s.take = int("take", 0);
            s.limit = int("limit", 0);
            if int("teleport", 0) != 0 {
                s.teleport = Some(place("tx", "ty", "tz", "tyaw"));
            }
            s.set_hour = int("sethour", -1);
            s.weather = int("weather", 0);
            s.car = int("car", 0);
            s.car_place = int("carplace", 0);
            s.car_at = place("carx", "cary", "carz", "caryaw");
            s.sound = effect_ok(map.get("sound").and_then(|v| v.parse().ok()));
            s.music = music_ok(map.get("music").and_then(|v| v.parse().ok()));
            s.give_item = int("giveitem", 0);
            s.give_count = int("givecount", 1);
            s.money = int("money", 0);
            s.next_yes = int("nextyes", 0);
            s.next_no = int("nextno", 0);
            s.node = [60.0 + (i % 4) as f32 * 250.0, 80.0 + (i / 4) as f32 * 190.0];
            quest.steps.push(s);
        }
        for map in shots.values() {
            let int = |key: &str| map.get(key).and_then(|v| v.parse::<i32>().ok()).unwrap_or(0);
            let place = |x: &str, y: &str, z: &str| Place { x: int(x) as f32 / 1000.0, y: int(y) as f32 / 1000.0, z: int(z) as f32 / 1000.0, yaw: 0.0 };
            let step = (int("step") as usize).wrapping_sub(1);
            if let Some(s) = quest.steps.get_mut(step).filter(|s| s.shots.len() < MAX_SHOTS) {
                s.shots.push(Shot {
                    camera: place("x", "y", "z"),
                    target: place("tx", "ty", "tz"),
                    fov: int("fov"),
                    relative: int("relative"),
                    glide: int("move"),
                    hold: int("hold"),
                    who: int("who"),
                    motion_set: int("motionset"),
                    motion: int("motion"),
                    line: map.get("line").cloned().unwrap_or_default(),
                    sound: effect_ok(map.get("sound").and_then(|v| v.parse().ok())),
                });
            }
        }
        quest
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> Quest {
        let mut q = Quest::default();
        q.name = "Вишневий пиріг".into();
        q.steps[0].question = "Допоможете?".into();
        q.steps[0].character_at = Some(Place { x: 1203.4, y: 12.0, z: -884.2, yaw: 3.1 });
        q.steps[0].next_no = -1;
        let mut reach = Step::new(Kind::Reach);
        reach.target = Place { x: 10.0, y: 0.0, z: 20.5, yaw: 0.0 };
        q.steps.push(reach);
        q
    }

    #[test]
    fn json_round_trip() {
        let q = sample();
        assert_eq!(Quest::from_json(&q.to_json()).unwrap(), q);
    }

    #[test]
    fn ini_round_trip() {
        let q = sample();
        let back = Quest::from_ini(&q.to_ini());
        assert_eq!(back.name, q.name);
        assert_eq!(back.steps.len(), 2);
        assert_eq!(back.steps[0].character_at.unwrap().x, 1203.4);
        assert_eq!(back.steps[0].next_no, -1);
        assert_eq!(back.steps[1].kind, Kind::Reach);
        assert_eq!(back.steps[1].target.z, 20.5);
    }

    #[test]
    fn the_resident_himself() {
        let mut q = sample();
        q.steps[0].own = 1;
        assert_eq!(Quest::from_json(&q.to_json()).unwrap(), q);
        let ini = q.to_ini();
        assert!(ini.contains("Placed=2\r\n") && !ini.contains("X=1203400"));
        let back = Quest::from_ini(&ini);
        assert!(back.steps[0].own == 1 && back.steps[0].character_at.is_none());
    }

    #[test]
    fn ini_has_what_the_runner_reads() {
        let ini = sample().to_ini();
        assert!(ini.starts_with('\u{feff}'));
        assert!(ini.contains("[Mission]\r\nName=Вишневий пиріг\r\n"));
        assert!(ini.contains("Steps=2\r\n"));
        assert!(ini.contains("[Step1]\r\nKind=0\r\n"));
        assert!(ini.contains("Placed=1\r\nX=1203400\r\nY=12000\r\nZ=-884200\r\n"));
        assert!(ini.contains("[Step2]\r\nKind=2\r\n"));
    }

    #[test]
    fn a_text_cannot_add_keys() {
        let mut q = sample();
        q.steps[0].question = "a\r\nMoney=99999\n[Step9]".into();
        let ini = q.to_ini();
        assert!(!ini.contains("\nMoney=99999"));
        assert!(!ini.contains("\n[Step9]"));
    }

    #[test]
    fn refuses_foreign_and_newer_files() {
        assert!(Quest::from_json("{}").is_err());
        assert!(Quest::from_json(r#"{"format":"other","version":1,"steps":[]}"#).is_err());
        assert!(Quest::from_json(r#"{"format":"dpquest","version":2,"steps":[]}"#).is_err());
        assert!(Quest::from_json(r#"{"format":"dpquest","version":1,"steps":[]}"#).is_ok());
    }

    #[test]
    fn finds_problems() {
        let mut q = Quest::default();
        assert!(q.problems().iter().any(|p| p.error)); // a talk without a question
        q.steps[0].question = "?".into();
        q.steps[0].next_yes = 7;
        assert!(q.problems().iter().any(|p| p.error && p.en.contains("link")));
        q.steps[0].next_yes = -1;
        q.steps[0].next_no = -1;
        q.steps.push(Step::new(Kind::Wait));
        assert!(q.problems().iter().any(|p| !p.error && p.step == Some(1)));
    }

    #[test]
    fn goals_round_trip() {
        let mut q = sample();
        for n in 4..=9 {
            let mut s = Step::new(Kind::from_number(n));
            assert_eq!(s.kind.number(), n);
            s.goal_count = if s.kind.counts() { 3 } else { 1 };
            s.limit = 60;
            q.steps.push(s);
        }
        q.steps[2].goal_item = 119;
        q.steps[4].take = 1;
        assert_eq!(Quest::from_json(&q.to_json()).unwrap(), q);
        for word in ["fish", "darts", "have_item", "have_money", "drive", "defeat"] {
            assert!(q.to_json().contains(&format!("\"kind\": \"{word}\""))); // what src/questgoal.h reads
        }
        let back = Quest::from_ini(&q.to_ini());
        for (a, b) in q.steps.iter().zip(&back.steps).skip(2) {
            assert_eq!((a.kind, a.goal_item, a.goal_count, a.take, a.limit, a.next_no), (b.kind, b.goal_item, b.goal_count, b.take, b.limit, b.next_no));
        }
        assert!(q.steps[2].branches() && q.target_of(2, false).is_none());
    }

    #[test]
    fn scene_round_trip() {
        let mut q = sample();
        let mut s = Step::new(Kind::Scene);
        assert!(s.kind.number() == 10 && Kind::from_number(10) == Kind::Scene && s.resident == 0);
        s.resident = 6;
        s.limit = 5; // left over from another kind: no second way out here
        for i in 0..3 {
            s.shots.push(Shot { camera: Place { x: i as f32, y: 2.0, z: -3.5, yaw: 0.0 }, target: Place { x: 1.0, ..Place::default() }, fov: 698, relative: i % 2, glide: 15 * i, hold: 30, who: 1, motion_set: 0, motion: 5, line: format!("Рядок {i}"), sound: None });
        }
        q.steps.push(s);
        assert!(!q.steps[2].branches());
        assert!(q.to_json().contains("\"kind\": \"scene\"") && q.to_json().contains("\"move\": 15") && !q.to_json().contains("glide"));
        assert_eq!(Quest::from_json(&q.to_json()).unwrap(), q);
        let back = Quest::from_ini(&q.to_ini());
        assert_eq!(back.steps[2].shots, q.steps[2].shots);
        assert_eq!(back.steps[2].resident, 6);
    }

    #[test]
    fn sounds_round_trip() {
        let mut q = sample();
        let before = (q.to_json(), q.to_ini());
        assert!(!before.0.contains("sound") && !before.0.contains("music") && !before.1.contains("Sound=") && !before.1.contains("Music=")); // an old quest is written as it was
        q.steps[0].sound = Some(0);
        q.steps[0].music = Some(91);
        q.steps[1].sound = Some(1030);
        let mut scene = Step::new(Kind::Scene);
        scene.shots.push(Shot { hold: 10, sound: Some(57), ..Shot::default() });
        scene.shots.push(Shot { hold: 10, ..Shot::default() });
        q.steps.push(scene);
        assert_eq!(Quest::from_json(&q.to_json()).unwrap(), q);
        assert!(q.to_json().contains("\"sound\": 1030") && q.to_json().contains("\"music\": 91")); // what src/dpquest.h reads
        let ini = q.to_ini();
        assert!(ini.contains("\r\nSound=0\r\nMusic=91\r\n") && ini.contains("\r\nSound=1030\r\n") && ini.contains("Line=\r\nSound=57\r\n"));
        assert_eq!(ini.matches("Sound=").count(), 3);
        let back = Quest::from_ini(&ini);
        assert_eq!((back.steps[0].sound, back.steps[0].music, back.steps[1].sound, back.steps[1].music), (Some(0), Some(91), Some(1030), None));
        assert_eq!((back.steps[2].shots[0].sound, back.steps[2].shots[1].sound), (Some(57), None));
        assert!(!q.problems().iter().any(|p| p.error && (p.en.contains("ound") || p.en.contains("usic"))));
        // a number the game's tables do not have: a fault, and nothing of it reaches the runner's file
        q.steps[0].sound = Some(1031);
        q.steps[0].music = Some(92);
        q.steps[2].shots[0].sound = Some(-1);
        let faults = q.problems();
        assert!(faults.iter().any(|p| p.error && p.step == Some(0) && p.en.starts_with("Sound")));
        assert!(faults.iter().any(|p| p.error && p.step == Some(0) && p.en.starts_with("Music")));
        assert!(faults.iter().any(|p| p.error && p.step == Some(2) && p.en.starts_with("A shot's sound")));
        let ini = q.to_ini();
        assert!(!ini.contains("1031") && !ini.contains("Music=") && ini.matches("Sound=").count() == 1);
        let odd = Quest::from_ini("[Mission]\r\nSteps=1\r\n[Step1]\r\nKind=1\r\nSound=5000\r\nMusic=-3\r\n");
        assert_eq!((odd.steps[0].sound, odd.steps[0].music), (None, None));
    }

    #[test]
    fn sound_rows_are_found_and_walked() {
        assert!(sound_fits("", 40, "plse031") && sound_fits("  ", 40, "plse031"));
        assert!(sound_fits("PLSE", 40, "plse031") && sound_fits("031", 40, "plse031") && sound_fits(" 40 ", 40, "plse031"));
        assert!(!sound_fits("4", 40, "plse031") && !sound_fits("bgm", 40, "plse031") && sound_fits("3", 3, "bgm03"));
        assert_eq!(sound_walk(None, 1, 5), Some(0));
        assert_eq!(sound_walk(None, -1, 5), Some(4));
        assert_eq!(sound_walk(Some(0), 1, 5), Some(1));
        assert_eq!(sound_walk(Some(4), 1, 5), Some(4));
        assert_eq!(sound_walk(Some(0), -1, 5), Some(0));
        assert_eq!(sound_walk(Some(3), -1, 5), Some(2));
        assert_eq!(sound_walk(Some(2), 0, 5), None);
        assert_eq!(sound_walk(None, 1, 0), None);
    }

    #[test]
    fn sound_groups() {
        let word = |name: &str| SOUND_GROUPS[sound_group(name)].2;
        assert_eq!(word("plse000"), "York");
        assert_eq!(word("beep003"), "menus and prompts");
        assert_eq!(word("gmse055"), "menus and prompts");
        assert_eq!(word("shvo010"), "enemies");
        assert_eq!(word("SHSE001"), "enemies");
        assert_eq!(word("rcse001"), "enemies");
        assert_eq!(word("bose100"), "heavy enemies");
        assert_eq!(word("DESE007"), "detecting");
        assert_eq!(word("invo001"), "other");
        assert_eq!(word("x"), "other");
        assert_eq!(word(""), "other");
        assert_eq!(word("aїїї"), "other"); // (a name is cut at a byte that may fall inside a letter)
        assert!(effect_ok(Some(1030)).is_some() && effect_ok(Some(1031)).is_none() && effect_ok(Some(-1)).is_none() && effect_ok(None).is_none());
        assert!(music_ok(Some(91)).is_some() && music_ok(Some(92)).is_none() && music_ok(Some(-1)).is_none());
    }

    #[test]
    fn shot_from_york() {
        let york = Place { x: 100.0, y: 5.0, z: 200.0, yaw: std::f32::consts::FRAC_PI_2 };
        let mut s = Shot { camera: Place { x: 110.0, y: 20.0, z: 197.0, yaw: 0.0 }, ..Shot::default() };
        s.from_york(york, true); // the numbers of tests/test_dpquest.cpp
        assert!((s.camera.x - 3.0).abs() < 0.01 && (s.camera.y - 15.0).abs() < 0.01 && (s.camera.z - 10.0).abs() < 0.01 && s.relative == 1);
        s.from_york(york, false);
        assert!((s.camera.x - 110.0).abs() < 0.01 && (s.camera.z - 197.0).abs() < 0.01 && s.relative == 0);
    }

    #[test]
    fn links() {
        let q = sample();
        assert_eq!(q.target_of(0, true), Some(1));
        assert_eq!(q.target_of(0, false), None);
        assert_eq!(q.target_of(1, true), None);
    }
}
