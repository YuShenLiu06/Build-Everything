//! CPU rasterizer for the orthographic batch and persistent perspective observer.
use std::io::{self, Read, Write};
type V = [f32; 3];
fn dot(a: V, b: V) -> f32 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}
fn cross(a: V, b: V) -> V {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}
fn dir(yaw: f32, pitch: f32) -> V {
    let (s, c) = yaw.to_radians().sin_cos();
    let (p, q) = pitch.to_radians().sin_cos();
    [q * s, p, q * c]
}
#[derive(Clone, Copy)]
struct Vertex {
    pos: V,
    n: V,
    uv: [f32; 2],
    color: V,
}
struct Mesh {
    v: Vec<Vertex>,
    faces: Vec<[usize; 3]>,
    tex: Vec<u8>,
    tw: usize,
    th: usize,
}
struct View {
    size: usize,
    points: Vec<V>,
}
struct Camera {
    position: V,
    yaw: f32,
    pitch: f32,
    fov: f32,
}

enum Projection<'a> {
    Orthographic(&'a View),
    Perspective(&'a Camera),
}

#[derive(Clone, Copy)]
struct ClipVertex {
    point: V,
    weights: V,
}

struct RasterBand {
    width: usize,
    first_row: usize,
    depth: Vec<f32>,
}

impl RasterBand {
    fn new(width: usize, first_row: usize, rows: usize) -> Self {
        Self {
            width,
            first_row,
            depth: vec![f32::NEG_INFINITY; width * rows],
        }
    }

    fn end_row(&self) -> usize {
        self.first_row + self.depth.len() / self.width
    }
}

struct ScreenTriangle {
    face: [usize; 3],
    points: [V; 3],
    weights: [V; 3],
}

const NEAR: f32 = 0.05;

fn clip_near(input: [ClipVertex; 3], clipped: &mut [ClipVertex; 4]) -> usize {
    let mut count = 0;
    let mut a = input[2];
    for b in input {
        let a_inside = a.point[2] >= NEAR;
        let b_inside = b.point[2] >= NEAR;
        if a_inside != b_inside {
            let t = (NEAR - a.point[2]) / (b.point[2] - a.point[2]);
            let blend = |u: V, v: V| std::array::from_fn(|i| u[i] + t * (v[i] - u[i]));
            clipped[count] = ClipVertex {
                point: blend(a.point, b.point),
                weights: blend(a.weights, b.weights),
            };
            clipped[count].point[2] = NEAR;
            count += 1;
        }
        if b_inside {
            clipped[count] = b;
            count += 1;
        }
        a = b;
    }
    count
}

impl Mesh {
    fn project(&self, size: usize, yaw: f32, pitch: f32, zoom: f32) -> View {
        let z = dir(yaw, pitch);
        let x = dir(yaw + 90., 0.);
        let y = cross(x, z);
        let mut lo = [f32::INFINITY; 2];
        let mut hi = [f32::NEG_INFINITY; 2];
        let mut points: Vec<_> = self
            .v
            .iter()
            .map(|v| {
                let p = [dot(v.pos, x), dot(v.pos, y), dot(v.pos, z)];
                for i in 0..2 {
                    lo[i] = lo[i].min(p[i]);
                    hi[i] = hi[i].max(p[i]);
                }
                p
            })
            .collect();
        let scale = size as f32 * 0.89 * zoom / (hi[0] - lo[0]).max(hi[1] - lo[1]).max(0.01);
        for p in &mut points {
            for i in 0..2 {
                p[i] = (p[i] - (lo[i] + hi[i]) * 0.5) * scale + size as f32 * 0.5;
            }
        }
        View { size, points }
    }

    fn raster(&self, view: &View, mut draw: impl FnMut(usize, [usize; 3], V, &[u8])) -> Vec<f32> {
        let n = view.size;
        let mut band = RasterBand::new(n, 0, n);
        for &face in &self.faces {
            let points = face.map(|i| view.points[i]);
            self.triangle(&mut band, face, points, None, &mut draw);
        }
        band.depth
    }

    fn raster_perspective(
        &self,
        n: usize,
        cam: &Camera,
        image: &mut [[u8; 3]],
        shade: impl Fn([usize; 3], V, &[u8]) -> [u8; 3] + Sync,
    ) {
        let forward = dir(180. - cam.yaw, cam.pitch);
        let right = dir(90. - cam.yaw, 0.);
        let down = cross(forward, right);
        let points: Vec<V> = self
            .v
            .iter()
            .map(|v| {
                let offset = std::array::from_fn(|i| v.pos[i] - cam.position[i]);
                [dot(offset, right), dot(offset, down), dot(offset, forward)]
            })
            .collect();
        let half = n as f32 * 0.5;
        let focal = half / (cam.fov.to_radians() * 0.5).tan();
        let project = |[x, y, z]: V| [half + focal * x / z, half + focal * y / z, 1. / z];
        let workers = std::thread::available_parallelism()
            .map_or(1, |cores| cores.get())
            .min(4);
        let rows_per_band = n.div_ceil(workers);
        let mut bands: Vec<Vec<ScreenTriangle>> =
            (0..n.div_ceil(rows_per_band)).map(|_| Vec::new()).collect();
        for &face in &self.faces {
            let vertices = face.map(|i| points[i]);
            let input = std::array::from_fn(|i| ClipVertex {
                point: vertices[i],
                weights: std::array::from_fn(|j| if i == j { 1. } else { 0. }),
            });
            let mut clipped = [input[0]; 4];
            let count = clip_near(input, &mut clipped);
            if count < 3 {
                continue;
            }
            let projected = clipped.map(|vertex| project(vertex.point));
            for i in 1..count - 1 {
                let corners = [0, i, i + 1];
                let points = corners.map(|j| projected[j]);
                let min_x = points.iter().map(|p| p[0]).fold(f32::INFINITY, f32::min);
                let max_x = points
                    .iter()
                    .map(|p| p[0])
                    .fold(f32::NEG_INFINITY, f32::max);
                if min_x >= n as f32 || max_x <= 0. {
                    continue;
                }
                let first = points
                    .iter()
                    .map(|p| p[1])
                    .fold(f32::INFINITY, f32::min)
                    .max(0.) as usize;
                let end = (points
                    .iter()
                    .map(|p| p[1])
                    .fold(f32::NEG_INFINITY, f32::max)
                    .ceil() as usize)
                    .min(n);
                if first >= end {
                    continue;
                }
                let weights = corners.map(|j| clipped[j].weights);
                for band in &mut bands[first / rows_per_band..=(end - 1) / rows_per_band] {
                    band.push(ScreenTriangle {
                        face,
                        points,
                        weights,
                    });
                }
            }
        }
        std::thread::scope(|scope| {
            for (index, (strip, triangles)) in
                image.chunks_mut(n * rows_per_band).zip(bands).enumerate()
            {
                let shade = &shade;
                scope.spawn(move || {
                    let mut band = RasterBand::new(n, index * rows_per_band, strip.len() / n);
                    let mut draw = |k: usize, face, bary, tex: &[u8]| {
                        strip[k] = shade(face, bary, tex);
                    };
                    for triangle in triangles {
                        self.triangle(
                            &mut band,
                            triangle.face,
                            triangle.points,
                            Some(triangle.weights),
                            &mut draw,
                        );
                    }
                });
            }
        });
    }

    fn triangle(
        &self,
        band: &mut RasterBand,
        face: [usize; 3],
        [a, b, c]: [V; 3],
        source: Option<[V; 3]>,
        draw: &mut impl FnMut(usize, [usize; 3], V, &[u8]),
    ) {
        let x1 = b[0] - a[0];
        let y1 = b[1] - a[1];
        let x2 = c[0] - a[0];
        let y2 = c[1] - a[1];
        let det = x1 * y2 - x2 * y1;
        if det.abs() < 0.00001 {
            return;
        }
        let [u, v, w] = face.map(|i| self.v[i].uv);
        let n = band.width;
        let lo = |i: usize| a[i].min(b[i]).min(c[i]).max(0.) as usize;
        let hi = |i: usize| (a[i].max(b[i]).max(c[i]).ceil() as usize).min(n);
        for j in lo(1).max(band.first_row)..hi(1).min(band.end_row()) {
            let dy = j as f32 + 0.5 - a[1];
            for i in lo(0)..hi(0) {
                let dx = i as f32 + 0.5 - a[0];
                let q = (dx * y2 - dy * x2) / det;
                let r = (dy * x1 - dx * y1) / det;
                let p = 1. - q - r;
                if p.min(q).min(r) < -0.0001 {
                    continue;
                }
                let k = (j - band.first_row) * n + i;
                let z = a[2] * p + b[2] * q + c[2] * r;
                if z <= band.depth[k] {
                    continue;
                }
                let [p, q, r] = match source {
                    Some(weights) => {
                        let projective = [a[2] * p / z, b[2] * q / z, c[2] * r / z];
                        std::array::from_fn(|j| dot(weights.map(|w| w[j]), projective))
                    }
                    None => [p, q, r],
                };
                let uv = |axis: usize, len: usize| {
                    (((u[axis] * p + v[axis] * q + w[axis] * r) * len as f32) as usize).min(len - 1)
                };
                let idx = 4 * (uv(1, self.th) * self.tw + uv(0, self.tw));
                let rgba = &self.tex[idx..idx + 4];
                if rgba[3] < 24 {
                    continue;
                }
                band.depth[k] = z;
                draw(k, face, [p, q, r], rgba);
            }
        }
    }

    fn render(&self, sun: &View, shadow: &[f32], size: usize, cam: V) -> Vec<u8> {
        let view = self.project(size * 2, cam[0], cam[1], cam[2]);
        self.shade(sun, shadow, size, Projection::Orthographic(&view))
    }

    fn shade(
        &self,
        sun: &View,
        shadow: &[f32],
        size: usize,
        projection: Projection<'_>,
    ) -> Vec<u8> {
        let n = size * 2;
        let mut image = vec![[0u8; 3]; n * n];
        for (y, row) in image.chunks_mut(n).enumerate() {
            let t = y as f32 / n as f32;
            row.fill([
                (123. + 102. * t) as u8,
                (181. + 58. * t) as u8,
                (231. + 20. * t) as u8,
            ]);
        }
        let light = dir(-32., 48.);
        let sw = sun.size;
        let shade = |face: [usize; 3], bary: V, tex: &[u8]| {
            let normal = self.v[face[0]].n;
            let lambert = dot(normal, light).max(0.);
            let mut occ = 0.;
            if lambert > 0. {
                let [x, y, z]: V =
                    std::array::from_fn(|axis| dot(face.map(|i| sun.points[i][axis]), bary));
                let bias = 0.045 + 0.055 * (1. - lambert);
                for oy in -1..=1 {
                    for ox in -1..=1 {
                        let i = (x as i32 + ox).clamp(0, sw as i32 - 1) as usize;
                        let j = (y as i32 + oy).clamp(0, sw as i32 - 1) as usize;
                        if shadow[j * sw + i] > z + bias {
                            occ += 1. / 9.;
                        }
                    }
                }
            }
            let sky = 0.64 + 0.15 * normal[1] + 0.035 * normal[2];
            let sunlit = lambert * (1. - occ) * 0.56;
            let ambient = [0.96, 1.01, 1.11];
            let warm = [1.12, 1.015, 0.86];
            std::array::from_fn(|c| {
                let tint = dot(face.map(|i| self.v[i].color[c]), bary)
                    .max(0.)
                    .powf(0.68);
                let radiance = tint * (ambient[c] * sky + warm[c] * sunlit);
                (tex[c] as f32 * radiance) as u8
            })
        };
        match projection {
            Projection::Perspective(cam) => self.raster_perspective(n, cam, &mut image, shade),
            Projection::Orthographic(view) => {
                self.raster(view, |k, face, bary, tex| image[k] = shade(face, bary, tex));
            }
        }
        let mut out = Vec::with_capacity(size * size * 3);
        for j in (0..n).step_by(2) {
            for i in (0..n).step_by(2) {
                let k = j * n + i;
                for c in 0..3 {
                    let sum = image[k][c] as u16
                        + image[k + 1][c] as u16
                        + image[k + n][c] as u16
                        + image[k + n + 1][c] as u16;
                    out.push(((sum + 2) / 4) as u8);
                }
            }
        }
        out
    }
}

fn word(bytes: &[u8]) -> u32 {
    u32::from_le_bytes(bytes[..4].try_into().unwrap())
}

fn main() -> io::Result<()> {
    let observe = std::env::args().nth(1).as_deref() == Some("--observe");
    let mut input = io::stdin().lock();
    let mut header = [0u8; 24];
    input.read_exact(&mut header)?;
    let [nv, nt, tw, th, size, nc] = std::array::from_fn(|i| word(&header[i * 4..]) as usize);
    let mut raw = vec![0u8; nc * 12 + nv * 44 + nt * 12 + tw * th * 4];
    input.read_exact(&mut raw)?;
    let mut words = raw.chunks_exact(4).map(word);
    let mut float = || f32::from_bits(words.next().unwrap());
    let cams: Vec<V> = (0..nc).map(|_| std::array::from_fn(|_| float())).collect();
    let v = (0..nv)
        .map(|_| Vertex {
            pos: std::array::from_fn(|_| float()),
            n: std::array::from_fn(|_| float()),
            uv: std::array::from_fn(|_| float()),
            color: std::array::from_fn(|_| float()),
        })
        .collect();
    let faces = (0..nt)
        .map(|_| std::array::from_fn(|_| words.next().unwrap() as usize))
        .collect();
    let tex_offset = raw.len() - tw * th * 4;
    let tex = raw.split_off(tex_offset);
    drop(raw);
    let mesh = Mesh {
        v,
        faces,
        tex,
        tw,
        th,
    };
    let sun = mesh.project(3072, -32., 48., 1.06);
    let shadow = mesh.raster(&sun, |_, _, _, _| {});
    let mut out = io::stdout().lock();
    if observe {
        let mut raw_cam = [0u8; 24];
        loop {
            if input.read(&mut raw_cam[..1])? == 0 {
                return Ok(());
            }
            input.read_exact(&mut raw_cam[1..])?;
            let [x, y, z, yaw, pitch, fov] =
                std::array::from_fn(|i| f32::from_bits(word(&raw_cam[i * 4..])));
            let camera = Camera {
                position: [x, y, z],
                yaw,
                pitch,
                fov,
            };
            out.write_all(&mesh.shade(&sun, &shadow, size, Projection::Perspective(&camera)))?;
            out.flush()?;
        }
    }
    for group in cams.chunks(4) {
        std::thread::scope(|scope| -> io::Result<()> {
            let handles: Vec<_> = group
                .iter()
                .map(|&cam| {
                    let (m, s, d) = (&mesh, &sun, &shadow);
                    scope.spawn(move || m.render(s, d, size, cam))
                })
                .collect();
            for handle in handles {
                out.write_all(&handle.join().unwrap())?;
            }
            Ok(())
        })?;
    }
    Ok(())
}
