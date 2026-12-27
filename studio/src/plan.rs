//! A building's floor plan, put together as the game's own pause map does it (see src/planmap.h of the mod).
//!
//! Indoors the game shows no tiles of the town. A small layout file per floor lays out pieces of one or two pictures; the mod
//! tells where the layout's origin lies in the world and how many world units one pixel of the plan is:
//!
//!     pixel of the plan = ((x - origin x) / scale, (z - origin z) / scale)        no turn, +x to the right, +z down
//!
//! Everything here comes from the running game's own files, through the mod, and is treated as data that may be broken: every
//! count and offset is checked, and a file that makes no sense gives no plan instead of a wrong one.

/// One piece of a layout: a rectangle cut out of a picture.
#[derive(Clone, Debug, PartialEq)]
pub struct Part {
    pub rect: [f32; 4], // x0, y0, x1, y1 from the part's own place
    pub uv: [f32; 4],   // u0, v0, u1, v1 of the picture
    pub name: usize,    // which of the layout's picture names
    pub scale: [f32; 2],
    pub at: [f32; 2],
    pub turn: f32, // radians, about the part's own place
}

#[derive(Clone, Debug, Default, PartialEq)]
pub struct Layout {
    pub names: Vec<String>, // "smap00.dds"
    pub group: [f32; 2],    // the place of the one group all parts belong to
    pub parts: Vec<Part>,
}

const MOST_PARTS: usize = 64;
const MOST_NAMES: usize = 8;

/// The layout file (.XLY): a list of file names, a list of picture names, then groups (20h bytes each), parts (50h) and points.
pub fn parse_layout(b: &[u8]) -> Option<Layout> {
    let u32_at = |o: usize| Some(u32::from_le_bytes(b.get(o..o + 4)?.try_into().ok()?) as usize);
    let f32_at = |o: usize| Some(f32::from_le_bytes(b.get(o..o + 4)?.try_into().ok()?)).filter(|v| v.is_finite() && v.abs() < 1.0e6);
    let second = u32_at(0)?;
    let mut at = 8;
    let mut lists: [Vec<String>; 2] = [Vec::new(), Vec::new()];
    for (which, list) in lists.iter_mut().enumerate() {
        let count = u32_at(if which == 0 { 4 } else { at })?;
        if which == 1 {
            at += 4;
        }
        if count > MOST_NAMES {
            return None;
        }
        for _ in 0..count {
            let len = *b.get(at)? as usize;
            let raw = b.get(at + 1..at + 1 + len)?;
            let text: String = raw.iter().take_while(|&&c| c != 0).map(|&c| c as char).collect();
            if !text.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'.' || c == b'_') {
                return None;
            }
            list.push(text.to_ascii_lowercase());
            at += 1 + len;
        }
    }
    if second < at || second > b.len() {
        return None;
    }
    let groups = u32_at(second)?;
    if groups != 1 {
        return None; // every plan of the game has one group; anything else is not laid out the way this code knows
    }
    let g = second + 16;
    let group = [f32_at(g + 8)?, f32_at(g + 12)?];
    let p = g + groups * 0x20;
    let count = u32_at(p)?;
    if count == 0 || count > MOST_PARTS {
        return None;
    }
    let mut parts = Vec::with_capacity(count);
    for i in 0..count {
        let o = p + 16 + i * 0x50;
        b.get(o..o + 0x50)?; // the whole record must be there
        let four = |o: usize| Some([f32_at(o)?, f32_at(o + 4)?, f32_at(o + 8)?, f32_at(o + 12)?]);
        let name = i16::from_le_bytes(b.get(o + 0x32..o + 0x34)?.try_into().ok()?);
        let visible = *b.get(o + 0x4C)? != 0;
        let part = Part {
            rect: four(o)?,
            uv: four(o + 0x10)?,
            name: name.max(0) as usize,
            scale: [f32_at(o + 0x38)?, f32_at(o + 0x3C)?],
            at: [f32_at(o + 0x40)?, f32_at(o + 0x44)?],
            turn: f32_at(o + 0x48)?,
        };
        if visible && name >= 0 && (name as usize) < lists[1].len() {
            parts.push(part);
        }
    }
    Some(Layout { names: std::mem::take(&mut lists[1]), group, parts })
}

/// A picture of the game as it comes (a DDS file with DXT1 data); a pixel is read out of its block when it is wanted, so a
/// picture of 4096 x 4096 is never unpacked whole.
pub struct Atlas {
    pub w: usize,
    pub h: usize,
    data: Vec<u8>,
}

impl Atlas {
    pub fn new(dds: Vec<u8>) -> Option<Atlas> {
        let u32_at = |o: usize| Some(u32::from_le_bytes(dds.get(o..o + 4)?.try_into().ok()?));
        if u32_at(0)? != 0x2053_4444 || u32_at(84)? != 0x3154_5844 {
            return None;
        }
        let (h, w) = (u32_at(12)? as usize, u32_at(16)? as usize);
        if w < 4 || h < 4 || w > 4096 || h > 4096 || w % 4 != 0 || h % 4 != 0 || dds.len() < 128 + (w / 4) * (h / 4) * 8 {
            return None;
        }
        Some(Atlas { w, h, data: dds })
    }

    /// The colour at a pixel, [r, g, b, a]; outside the picture nothing (a = 0).
    pub fn pixel(&self, x: i64, y: i64) -> [u8; 4] {
        if x < 0 || y < 0 || x >= self.w as i64 || y >= self.h as i64 {
            return [0; 4];
        }
        let (x, y) = (x as usize, y as usize);
        let b = &self.data[128 + ((y / 4) * (self.w / 4) + x / 4) * 8..][..8];
        let (c0, c1) = (u16::from_le_bytes([b[0], b[1]]), u16::from_le_bytes([b[2], b[3]]));
        let rgb = |c: u16| [((c >> 11) as u32 * 255 / 31) as u8, ((c >> 5 & 63) as u32 * 255 / 63) as u8, ((c & 31) as u32 * 255 / 31) as u8];
        let (a, z) = (rgb(c0), rgb(c1));
        let mix = |wa: u32, wz: u32| [0, 1, 2].map(|i| ((a[i] as u32 * wa + z[i] as u32 * wz) / (wa + wz)) as u8);
        let colour = match ((b[4 + y % 4] >> ((x % 4) * 2)) & 3, c0 > c1) {
            (0, _) => a,
            (1, _) => z,
            (2, true) => mix(2, 1),
            (2, false) => mix(1, 1),
            (_, true) => mix(1, 2),
            (_, false) => return [0; 4], // the see-through colour of DXT1
        };
        [colour[0], colour[1], colour[2], 255]
    }
}

/// A plan as one picture.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Picture {
    pub w: usize,
    pub h: usize,
    pub rgba: Vec<u8>,
    pub min: [f32; 2],  // the picture's corner, in pixels of the plan
    pub size: [f32; 2], // what it covers, in pixels of the plan
}

/// Where a part's corner lands on the plan: turned about the part's own place, then moved there.
fn corner(p: &Part, group: [f32; 2], x: f32, y: f32) -> [f32; 2] {
    let (sin, cos) = p.turn.sin_cos();
    let (x, y) = (x * p.scale[0], y * p.scale[1]);
    [p.at[0] - group[0] + cos * x - sin * y, p.at[1] - group[1] + sin * x + cos * y]
}

/// Lays the parts out. `atlases` are the pictures by the name the layout calls them ("smap00.dds"); `most` is the longer side
/// of the result at most (a large plan is made smaller, each pixel the mean of what it covers).
pub fn compose(layout: &Layout, atlases: &[(String, Atlas)], most: usize) -> Option<Picture> {
    let atlas_of = |p: &Part| layout.names.get(p.name).and_then(|n| atlases.iter().find(|(name, _)| name == n)).map(|(_, a)| a);
    let usable = |p: &&Part| atlas_of(p).is_some() && p.rect[2] != p.rect[0] && p.rect[3] != p.rect[1] && p.scale[0] != 0.0 && p.scale[1] != 0.0;
    let parts: Vec<&Part> = layout.parts.iter().filter(usable).collect();
    let (mut min, mut max) = ([f32::MAX; 2], [f32::MIN; 2]);
    for p in &parts {
        for (x, y) in [(p.rect[0], p.rect[1]), (p.rect[2], p.rect[1]), (p.rect[0], p.rect[3]), (p.rect[2], p.rect[3])] {
            let c = corner(p, layout.group, x, y);
            for i in 0..2 {
                min[i] = min[i].min(c[i]);
                max[i] = max[i].max(c[i]);
            }
        }
    }
    let size = [max[0] - min[0], max[1] - min[1]];
    if parts.is_empty() || most < 16 || !(size[0] >= 8.0 && size[1] >= 8.0 && size[0] <= 16384.0 && size[1] <= 16384.0) {
        return None;
    }
    let factor = (most as f32 / size[0].max(size[1])).min(1.0); // pixels of the result per pixel of the plan
    // (a part turned a quarter has corners a hair off whole pixels: that must not add a row)
    let (w, h) = (((size[0] * factor - 0.01).ceil() as usize).max(1), ((size[1] * factor - 0.01).ceil() as usize).max(1));
    let samples = ((1.0 / factor).ceil() as usize).clamp(1, 3);
    let mut rgba = vec![0u8; w * h * 4];
    for p in &parts {
        let atlas = atlas_of(p)?;
        let (sin, cos) = p.turn.sin_cos();
        let (x0, y0, x1, y1) = (p.rect[0] * p.scale[0], p.rect[1] * p.scale[1], p.rect[2] * p.scale[0], p.rect[3] * p.scale[1]);
        let (lo, hi) = ([x0.min(x1), y0.min(y1)], [x0.max(x1), y0.max(y1)]);
        let place = [p.at[0] - layout.group[0], p.at[1] - layout.group[1]];
        // the part's box in the result
        let (mut from, mut to) = ([f32::MAX; 2], [f32::MIN; 2]);
        for (x, y) in [(p.rect[0], p.rect[1]), (p.rect[2], p.rect[1]), (p.rect[0], p.rect[3]), (p.rect[2], p.rect[3])] {
            let c = corner(p, layout.group, x, y);
            for i in 0..2 {
                from[i] = from[i].min((c[i] - min[i]) * factor);
                to[i] = to[i].max((c[i] - min[i]) * factor);
            }
        }
        let (px0, py0) = (from[0].floor().max(0.0) as usize, from[1].floor().max(0.0) as usize);
        let (px1, py1) = ((to[0].ceil() as usize).min(w), (to[1].ceil() as usize).min(h));
        for py in py0..py1 {
            for px in px0..px1 {
                let mut sum = [0u32; 4];
                let mut hits = 0u32;
                for sy in 0..samples {
                    for sx in 0..samples {
                        // the middle of this sample, in pixels of the plan, then in the part's own turned frame
                        let qx = min[0] + (px as f32 + (sx as f32 + 0.5) / samples as f32) / factor - place[0];
                        let qy = min[1] + (py as f32 + (sy as f32 + 0.5) / samples as f32) / factor - place[1];
                        let (lx, ly) = (cos * qx + sin * qy, -sin * qx + cos * qy);
                        if lx < lo[0] || lx >= hi[0] || ly < lo[1] || ly >= hi[1] {
                            continue;
                        }
                        let u = p.uv[0] + (lx - x0) / (x1 - x0) * (p.uv[2] - p.uv[0]);
                        let v = p.uv[1] + (ly - y0) / (y1 - y0) * (p.uv[3] - p.uv[1]);
                        let c = atlas.pixel((u * atlas.w as f32).floor() as i64, (v * atlas.h as f32).floor() as i64);
                        if c[3] != 0 {
                            hits += 1;
                            for i in 0..3 {
                                sum[i] += c[i] as u32;
                            }
                        }
                    }
                }
                if hits * 2 >= (samples * samples) as u32 {
                    let o = (py * w + px) * 4;
                    rgba[o] = (sum[0] / hits) as u8;
                    rgba[o + 1] = (sum[1] / hits) as u8;
                    rgba[o + 2] = (sum[2] / hits) as u8;
                    rgba[o + 3] = 255;
                }
            }
        }
    }
    Some(Picture { w, h, rgba, min, size })
}

/// What the mod says about the plan of a floor (GET /api/plan).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Choice {
    pub key: (i32, i32, i32), // the area, its second field, the floor
    pub layout: i32,
    pub origin: [f32; 2],
    pub scale: f32,
    pub first: i32,
    pub count: i32,
    pub pictures: Vec<(i32, String)>, // the number of the file, the name without its ending ("smap00")
}

pub fn parse_choice(body: &[u8]) -> Option<Choice> {
    let v: serde_json::Value = serde_json::from_slice(body).ok()?;
    let int = |key: &str| v.get(key).and_then(|x| x.as_i64()).filter(|n| n.abs() < 1_000_000_000).map(|n| n as i32);
    let pictures: Vec<(i32, String)> = v
        .get("pictures")?
        .as_array()?
        .iter()
        .filter_map(|p| Some((p.get("id")?.as_i64()? as i32, p.get("name")?.as_str()?.to_string())))
        .filter(|(id, name)| (0x97A..=0xA2C).contains(id) && !name.is_empty() && name.len() <= 10 && name.bytes().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit()))
        .take(4)
        .collect();
    let choice = Choice {
        key: (int("area")?, int("set")?, int("floor")?),
        layout: int("layout")?,
        origin: [int("ox")? as f32 / 1000.0, int("oz")? as f32 / 1000.0],
        scale: int("scale")? as f32 / 1_000_000.0,
        first: int("first")?,
        count: int("count")?,
        pictures,
    };
    let sound = (0x97A..=0xA2C).contains(&choice.layout) && choice.scale > 0.01 && choice.scale < 20.0 && (1..=16).contains(&choice.count) && !choice.pictures.is_empty();
    sound.then_some(choice)
}

/// A floor's plan, ready to be shown.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Plan {
    pub key: (i32, i32, i32),
    pub origin: [f32; 2],
    pub scale: f32, // world units per pixel of the plan
    pub first: i32,
    pub count: i32,
    pub picture: Picture,
}

impl Plan {
    /// The corner and the size of the picture in the world (x, z).
    pub fn world(&self) -> ([f32; 2], [f32; 2]) {
        let p = &self.picture;
        ([self.origin[0] + self.scale * p.min[0], self.origin[1] + self.scale * p.min[1]], [self.scale * p.size[0], self.scale * p.size[1]])
    }
}

pub const MOST: usize = 2048; // the longer side of a plan's picture as this program keeps it

pub fn build(choice: &Choice, layout: &[u8], pictures: Vec<(String, Vec<u8>)>) -> Option<Plan> {
    let layout = parse_layout(layout)?;
    let atlases: Vec<(String, Atlas)> = pictures.into_iter().filter_map(|(name, dds)| Some((format!("{name}.dds"), Atlas::new(dds)?))).collect();
    let picture = compose(&layout, &atlases, MOST)?;
    Some(Plan { key: choice.key, origin: choice.origin, scale: choice.scale, first: choice.first, count: choice.count, picture })
}

/// The floor's name as the game's map writes it: 1F, 2F upward; B1 for floor 0, B2 for -1.
pub fn floor_label(floor: i32) -> String {
    if floor >= 1 {
        format!("{floor}F")
    } else {
        format!("B{}", 1 - floor)
    }
}

#[cfg(test)]
pub mod tests {
    use super::*;

    /// A layout file with one group at `group` and the parts given as (rect, uv, name index, place, turn, visible).
    pub fn layout_bytes(names: &[&str], group: [f32; 2], parts: &[([f32; 4], [f32; 4], i16, [f32; 2], f32, bool)]) -> Vec<u8> {
        let mut b = vec![0u8; 8];
        b[4..8].copy_from_slice(&1u32.to_le_bytes());
        b.push(11);
        b.extend_from_slice(b"smap00.xpc\0");
        b.extend_from_slice(&(names.len() as u32).to_le_bytes());
        for n in names {
            b.push(n.len() as u8 + 1);
            b.extend_from_slice(n.as_bytes());
            b.push(0);
        }
        let second = b.len() as u32;
        b[0..4].copy_from_slice(&second.to_le_bytes());
        b.extend_from_slice(&1u32.to_le_bytes());
        b.extend_from_slice(&[0; 12]);
        for v in [1.0f32, 1.0, group[0], group[1], 0.0] {
            b.extend_from_slice(&v.to_le_bytes());
        }
        b.extend_from_slice(&[1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
        b.extend_from_slice(&(parts.len() as u32).to_le_bytes());
        b.extend_from_slice(&[0; 12]);
        for (rect, uv, name, at, turn, visible) in parts {
            let mut p = vec![0u8; 0x50];
            for (i, v) in rect.iter().chain(uv.iter()).chain([1.0f32; 4].iter()).enumerate() {
                p[i * 4..i * 4 + 4].copy_from_slice(&v.to_le_bytes());
            }
            p[0x32..0x34].copy_from_slice(&name.to_le_bytes());
            for (i, v) in [1.0f32, 1.0, at[0], at[1], *turn].iter().enumerate() {
                p[0x38 + i * 4..0x3C + i * 4].copy_from_slice(&v.to_le_bytes());
            }
            p[0x4C] = *visible as u8;
            b.extend_from_slice(&p);
        }
        b.extend_from_slice(&0u32.to_le_bytes());
        b.extend_from_slice(&[0; 12]);
        b
    }

    /// A DXT1 picture whose left half is red and right half blue; the top left block is see-through.
    pub fn atlas_bytes(w: usize, h: usize) -> Vec<u8> {
        let mut dds = vec![0u8; 128 + (w / 4) * (h / 4) * 8];
        dds[0..4].copy_from_slice(b"DDS ");
        dds[12..16].copy_from_slice(&(h as u32).to_le_bytes());
        dds[16..20].copy_from_slice(&(w as u32).to_le_bytes());
        dds[84..88].copy_from_slice(b"DXT1");
        for (i, block) in dds[128..].chunks_mut(8).enumerate() {
            let colour: u16 = if (i % (w / 4)) * 2 < w / 4 { 0xF800 } else { 0x001F };
            block[0..2].copy_from_slice(&colour.to_le_bytes());
            if i == 0 {
                block[0..2].copy_from_slice(&0u16.to_le_bytes()); // c0 <= c1 and every index 3: nothing
                block[4..8].copy_from_slice(&[0xFF; 4]);
            }
        }
        dds
    }

    fn at(p: &Picture, x: usize, y: usize) -> [u8; 4] {
        p.rgba[(y * p.w + x) * 4..][..4].try_into().unwrap()
    }

    #[test]
    fn reads_a_layout_and_refuses_broken_ones() {
        let b = layout_bytes(&["smap00.dds", "smap01.dds"], [100.0, 200.0], &[
            ([-8.0, -8.0, 8.0, 8.0], [0.0, 0.0, 0.5, 1.0], 0, [108.0, 208.0], 0.0, true),
            ([0.0, 0.0, 16.0, 16.0], [0.5, 0.0, 1.0, 1.0], 1, [116.0, 200.0], 0.0, true),
            ([0.0, 0.0, 16.0, 16.0], [0.5, 0.0, 1.0, 1.0], 1, [500.0, 500.0], 0.0, false), // hidden
            ([0.0, 0.0, 16.0, 16.0], [0.5, 0.0, 1.0, 1.0], 7, [500.0, 500.0], 0.0, true),  // a name the layout does not have
        ]);
        let l = parse_layout(&b).unwrap();
        assert_eq!(l.names, vec!["smap00.dds", "smap01.dds"]);
        assert_eq!(l.group, [100.0, 200.0]);
        assert_eq!(l.parts.len(), 2);
        assert_eq!((l.parts[1].name, l.parts[1].at), (1, [116.0, 200.0]));
        // cut anywhere before the end of its parts, it is no layout and nothing breaks (the points after them are not read)
        for n in 0..b.len() - 16 {
            assert!(parse_layout(&b[..n]).is_none(), "cut at {n}");
        }
        assert_eq!(parse_layout(&b[..b.len() - 16]), Some(l.clone()));
        let mut bad = b.clone();
        bad[4..8].copy_from_slice(&9u32.to_le_bytes()); // more file names than there can be
        assert!(parse_layout(&bad).is_none());
        let mut bad = b.clone();
        let second = u32::from_le_bytes(b[0..4].try_into().unwrap()) as usize;
        bad[second + 16 + 0x20..second + 16 + 0x24].copy_from_slice(&65u32.to_le_bytes()); // too many parts
        assert!(parse_layout(&bad).is_none());
        let mut bad = b.clone();
        bad[second..second + 4].copy_from_slice(&2u32.to_le_bytes()); // two groups
        assert!(parse_layout(&bad).is_none());
        let mut bad = b.clone();
        bad[second + 16 + 0x20 + 16..second + 16 + 0x20 + 20].copy_from_slice(&f32::NAN.to_le_bytes());
        assert!(parse_layout(&bad).is_none());
        let mut bad = b.clone();
        bad[0..4].copy_from_slice(&0xFFFF_FFF0u32.to_le_bytes());
        assert!(parse_layout(&bad).is_none());
        assert!(parse_layout(&layout_bytes(&["..\\x.dds"], [0.0, 0.0], &[([0.0, 0.0, 8.0, 8.0], [0.0; 4], 0, [0.0, 0.0], 0.0, true)])).is_none());
    }

    #[test]
    fn reads_a_picture_pixel_by_pixel() {
        let a = Atlas::new(atlas_bytes(16, 8)).unwrap();
        assert_eq!((a.w, a.h), (16, 8));
        assert_eq!(a.pixel(0, 0), [0, 0, 0, 0]);
        assert_eq!(a.pixel(5, 0), [255, 0, 0, 255]);
        assert_eq!(a.pixel(8, 7), [0, 0, 255, 255]);
        assert_eq!(a.pixel(15, 7), [0, 0, 255, 255]);
        assert_eq!(a.pixel(16, 0), [0; 4]);
        assert_eq!(a.pixel(-1, 3), [0; 4]);
        assert_eq!(a.pixel(3, 8), [0; 4]);
        let whole = atlas_bytes(16, 8);
        assert!(Atlas::new(whole[..whole.len() - 1].to_vec()).is_none());
        assert!(Atlas::new(b"nothing".to_vec()).is_none());
        let mut wide = atlas_bytes(16, 8);
        wide[16..20].copy_from_slice(&8192u32.to_le_bytes());
        assert!(Atlas::new(wide).is_none());
    }

    #[test]
    fn lays_the_parts_out() {
        // two parts side by side: the red half of the picture at the left, the blue half at the right, 32 x 32 each
        let b = layout_bytes(&["smap00.dds"], [10.0, 20.0], &[
            ([0.0, 0.0, 32.0, 32.0], [0.0, 0.0, 0.5, 1.0], 0, [10.0, 20.0], 0.0, true),
            ([-16.0, -16.0, 16.0, 16.0], [0.5, 0.0, 1.0, 1.0], 0, [58.0, 36.0], 0.0, true),
        ]);
        let atlases = vec![("smap00.dds".to_string(), Atlas::new(atlas_bytes(64, 64)).unwrap())];
        let p = compose(&parse_layout(&b).unwrap(), &atlases, 2048).unwrap();
        assert_eq!((p.w, p.h, p.min, p.size), (64, 32, [0.0, 0.0], [64.0, 32.0]));
        assert_eq!(at(&p, 0, 0), [0, 0, 0, 0]); // the see-through block of the picture stays empty
        assert_eq!(at(&p, 10, 10), [255, 0, 0, 255]);
        assert_eq!(at(&p, 31, 31), [255, 0, 0, 255]);
        assert_eq!(at(&p, 32, 0), [0, 0, 255, 255]);
        assert_eq!(at(&p, 63, 31), [0, 0, 255, 255]);
        // made smaller: the same picture at half the size, covering the same piece of the plan
        let small = compose(&parse_layout(&b).unwrap(), &atlases, 32).unwrap();
        assert_eq!((small.w, small.h, small.size), (32, 16, [64.0, 32.0]));
        assert_eq!(at(&small, 5, 5), [255, 0, 0, 255]);
        assert_eq!(at(&small, 20, 5), [0, 0, 255, 255]);
        // no picture of that name: no plan
        assert!(compose(&parse_layout(&b).unwrap(), &[("smap01.dds".to_string(), Atlas::new(atlas_bytes(64, 64)).unwrap())], 2048).is_none());
    }

    #[test]
    fn turns_a_part_about_its_own_place() {
        // a part 32 wide and 16 high, red left and blue right, turned a quarter: on the plan it is 16 wide and 32 high,
        // and what was its left end is now at the top (x' = cos x - sin y, y' = sin x + cos y)
        let b = layout_bytes(&["smap00.dds"], [0.0, 0.0], &[([0.0, 0.0, 32.0, 16.0], [0.25, 0.25, 0.75, 0.75], 0, [100.0, 50.0], std::f32::consts::FRAC_PI_2, true)]);
        let atlases = vec![("smap00.dds".to_string(), Atlas::new(atlas_bytes(64, 64)).unwrap())];
        let p = compose(&parse_layout(&b).unwrap(), &atlases, 2048).unwrap();
        assert_eq!((p.w, p.h), (16, 32));
        assert!((p.min[0] - 84.0).abs() < 0.01 && (p.min[1] - 50.0).abs() < 0.01, "{:?}", p.min);
        assert_eq!(at(&p, 8, 4), [255, 0, 0, 255]);
        assert_eq!(at(&p, 8, 28), [0, 0, 255, 255]);
    }

    #[test]
    fn reads_what_the_mod_says() {
        let body = br#"{"area":6,"set":0,"floor":1,"layout":2465,"ox":-216000,"oz":147000,"scale":199209,"first":0,"count":2,"pictures":[{"id":2463,"name":"smap00"}]}"#;
        let c = parse_choice(body).unwrap();
        assert_eq!((c.key, c.layout, c.origin, c.first, c.count), ((6, 0, 1), 0x9A1, [-216.0, 147.0], 0, 2));
        assert!((c.scale - 0.199209).abs() < 1e-6);
        assert_eq!(c.pictures, vec![(0x99F, "smap00".to_string())]);
        let text = String::from_utf8_lossy(body).to_string();
        for (from, to) in [("\"layout\":2465", "\"layout\":100"), ("\"scale\":199209", "\"scale\":0"), ("\"count\":2", "\"count\":99"), ("\"id\":2463", "\"id\":5"), ("smap00", "..\\\\x"), ("\"ox\":-216000", "\"ox\":\"a\"")] {
            assert!(text.contains(from));
            assert!(parse_choice(text.replace(from, to).as_bytes()).is_none(), "{to}");
        }
        assert!(parse_choice(b"not json").is_none());
    }

    /// With the game's own files, which are not in the repository: `DP_PLAN_DIR` names a folder with `layout.xly` and the
    /// pictures as `<name>.dds`; the plan is written there as `plan.png`, to be looked at.
    #[test]
    #[ignore]
    fn a_plan_of_the_game() {
        let dir = std::path::PathBuf::from(std::env::var("DP_PLAN_DIR").expect("DP_PLAN_DIR"));
        let layout = parse_layout(&std::fs::read(dir.join("layout.xly")).unwrap()).unwrap();
        let atlases: Vec<(String, Atlas)> = layout.names.iter().filter_map(|n| Some((n.clone(), Atlas::new(std::fs::read(dir.join(n)).ok()?)?))).collect();
        let p = compose(&layout, &atlases, MOST).unwrap();
        println!("{} parts, {} pictures, {} x {}, from {:?}, covering {:?}", layout.parts.len(), atlases.len(), p.w, p.h, p.min, p.size);
        image::save_buffer(dir.join("plan.png"), &p.rgba, p.w as u32, p.h as u32, image::ColorType::Rgba8).unwrap();
    }

    #[test]
    fn a_plan_knows_its_place_in_the_world() {
        let b = layout_bytes(&["smap00.dds"], [10.0, 20.0], &[([0.0, -32.0, 64.0, 0.0], [0.0, 0.0, 1.0, 1.0], 0, [10.0, 20.0], 0.0, true)]);
        let choice = Choice { key: (6, 0, 1), layout: 0x9A1, origin: [-216.0, 147.0], scale: 0.5, first: 0, count: 2, pictures: vec![(0x99F, "smap00".into())] };
        let plan = build(&choice, &b, vec![("smap00".to_string(), atlas_bytes(64, 64))]).unwrap();
        // the plan's pixels run from (0, -32) to (64, 0): half a unit each, from the origin
        assert_eq!(plan.world(), ([-216.0, 131.0], [32.0, 16.0]));
        assert!(build(&choice, &b[..40], vec![("smap00".to_string(), atlas_bytes(64, 64))]).is_none());
        assert!(build(&choice, &b, vec![("smap00".to_string(), b"junk".to_vec())]).is_none());
        assert_eq!((floor_label(1), floor_label(10), floor_label(0), floor_label(-1)), ("1F".to_string(), "10F".to_string(), "B1".to_string(), "B2".to_string()));
    }
}
