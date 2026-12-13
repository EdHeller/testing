//! Unpacks a tar stream into a folder: files, folders, GNU long names (L) and pax headers (x; g is ignored). Symbolic links are skipped
//! (the page's own untar skips them too); a hard link becomes a copy of the file it names.

use std::fs;
use std::io::{self, Read};
use std::path::Path;

fn field(b: &[u8]) -> String {
    let end = b.iter().position(|&c| c == 0).unwrap_or(b.len());
    String::from_utf8_lossy(&b[..end]).into_owned()
}

fn number(b: &[u8]) -> io::Result<u64> {
    if b[0] & 0x80 != 0 {
        // base-256 (GNU, for sizes of 8 GiB and more)
        return Ok(b[1..].iter().fold(u64::from(b[0] & 0x7f), |n, &c| (n << 8) | u64::from(c)));
    }
    let s = field(b);
    let s = s.trim_matches(|c: char| c == ' ' || c == '\0');
    if s.is_empty() {
        return Ok(0);
    }
    u64::from_str_radix(s, 8).map_err(|_| io::Error::new(io::ErrorKind::InvalidData, format!("bad number in tar header: {s:?}")))
}

fn read_data(r: &mut impl Read, size: u64) -> io::Result<Vec<u8>> {
    let mut v = Vec::with_capacity(size as usize);
    r.take(size).read_to_end(&mut v)?;
    if (v.len() as u64) < size {
        return Err(io::ErrorKind::UnexpectedEof.into());
    }
    skip(r, padding(size))?;
    Ok(v)
}

fn padding(size: u64) -> u64 {
    (512 - size % 512) % 512
}

fn skip(r: &mut impl Read, n: u64) -> io::Result<()> {
    io::copy(&mut r.take(n), &mut io::sink()).map(|_| ())
}

/// The pax records ("<len> <key>=<value>\n") this needs: path and size.
fn pax(data: &[u8]) -> (Option<String>, Option<u64>) {
    let (mut path, mut size) = (None, None);
    let mut rest = data;
    while let Some(sp) = rest.iter().position(|&c| c == b' ') {
        let Ok(len) = std::str::from_utf8(&rest[..sp]).unwrap_or("").parse::<usize>() else { break };
        if len <= sp || len > rest.len() {
            break;
        }
        let record = &rest[sp + 1..len];
        let record = record.strip_suffix(b"\n").unwrap_or(record);
        if let Some(eq) = record.iter().position(|&c| c == b'=') {
            let value = String::from_utf8_lossy(&record[eq + 1..]).into_owned();
            match &record[..eq] {
                b"path" => path = Some(value),
                b"size" => size = value.parse().ok(),
                _ => {}
            }
        }
        rest = &rest[len..];
    }
    (path, size)
}

/// Unpacks `r` into `root`; returns how many files it wrote.
pub fn untar(mut r: impl Read, root: &Path) -> io::Result<usize> {
    let mut header = [0u8; 512];
    let (mut long_name, mut pax_path, mut pax_size): (Option<String>, Option<String>, Option<u64>) = (None, None, None);
    let mut files = 0;
    loop {
        if let Err(e) = r.read_exact(&mut header) {
            return if e.kind() == io::ErrorKind::UnexpectedEof { Ok(files) } else { Err(e) };
        }
        if header.iter().all(|&c| c == 0) {
            return Ok(files);
        }
        let kind = header[156];
        let mut size = number(&header[124..136])?;
        match kind {
            b'L' => {
                long_name = Some(field(&read_data(&mut r, size)?));
                continue;
            }
            b'x' => {
                (pax_path, pax_size) = pax(&read_data(&mut r, size)?);
                continue;
            }
            b'g' => {
                read_data(&mut r, size)?;
                continue;
            }
            _ => {}
        }
        let mut name = field(&header[0..100]);
        if &header[257..262] == b"ustar" {
            let prefix = field(&header[345..500]);
            if !prefix.is_empty() {
                name = format!("{prefix}/{name}");
            }
        }
        if let Some(n) = long_name.take() {
            name = n;
        }
        if let Some(n) = pax_path.take() {
            name = n;
        }
        if let Some(s) = pax_size.take() {
            size = s;
        }
        let Some(path) = shell::path_inside(root, &name) else {
            return Err(io::Error::new(io::ErrorKind::InvalidData, format!("{name}: outside the folder")));
        };
        match kind {
            b'0' | 0 | b'7' => {
                if let Some(parent) = path.parent() {
                    fs::create_dir_all(parent)?;
                }
                let mut f = fs::File::create(&path)?;
                let n = io::copy(&mut (&mut r).take(size), &mut f)?;
                if n < size {
                    return Err(io::ErrorKind::UnexpectedEof.into());
                }
                skip(&mut r, padding(size))?;
                files += 1;
            }
            b'5' => {
                fs::create_dir_all(&path)?;
                skip(&mut r, size + padding(size))?;
            }
            b'1' => {
                let target = field(&header[157..257]);
                if let Some(t) = shell::path_inside(root, &target) {
                    if t.is_file() {
                        if let Some(parent) = path.parent() {
                            fs::create_dir_all(parent)?;
                        }
                        fs::copy(&t, &path)?;
                        files += 1;
                    }
                }
                skip(&mut r, size + padding(size))?;
            }
            _ => skip(&mut r, size + padding(size))?, // symbolic links, devices, fifos
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn header(name: &str, kind: u8, size: usize) -> Vec<u8> {
        let mut h = vec![0u8; 512];
        h[..name.len()].copy_from_slice(name.as_bytes());
        h[124..135].copy_from_slice(format!("{size:011o}").as_bytes());
        h[156] = kind;
        h[257..263].copy_from_slice(b"ustar\0");
        h
    }
    fn data(d: &[u8]) -> Vec<u8> {
        let mut v = d.to_vec();
        v.resize(d.len().div_ceil(512) * 512, 0);
        v
    }

    #[test]
    fn unpacks() {
        let dir = std::env::temp_dir().join(format!("tar-test-{}", std::process::id()));
        let long = format!("{}/long.txt", "d".repeat(120));
        let mut t = Vec::new();
        t.extend(header("a/", b'5', 0));
        t.extend(header("a/b.txt", b'0', 5));
        t.extend(data(b"hello"));
        t.extend(header("././@LongLink", b'L', long.len() + 1));
        t.extend(data(format!("{long}\0").as_bytes()));
        t.extend(header("ignored", b'0', 2));
        t.extend(data(b"hi"));
        let rec = "18 path=pax/p.txt\n";
        t.extend(header("pax", b'x', rec.len()));
        t.extend(data(rec.as_bytes()));
        t.extend(header("short", b'0', 3));
        t.extend(data(b"pax"));
        t.extend(header("link", b'2', 0));
        t.extend(vec![0u8; 1024]);
        assert_eq!(untar(&t[..], &dir).unwrap(), 3);
        assert_eq!(fs::read(dir.join("a/b.txt")).unwrap(), b"hello");
        assert_eq!(fs::read(dir.join(&long)).unwrap(), b"hi");
        assert_eq!(fs::read(dir.join("pax/p.txt")).unwrap(), b"pax");
        assert!(!dir.join("link").exists());
        fs::remove_dir_all(&dir).unwrap();
    }
}
