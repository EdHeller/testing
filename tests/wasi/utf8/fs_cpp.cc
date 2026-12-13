// std::filesystem, iostreams and strings with UTF-8 names and text.
#include <algorithm>
#include <cassert>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>
namespace fs = std::filesystem;
static int failures;
#define CHECK(c) do { if (!(c)) { std::cout << "FAIL line " << __LINE__ << ": " #c "\n"; ++failures; } } while (0)

int main() {
  fs::path dir = fs::u8path("データ/サブ😀");
  CHECK(fs::create_directories(dir));
  fs::path file = dir / fs::u8path("ファイル.txt");
  {
    std::ofstream out(file);
    CHECK(out.is_open());
    out << "héllo wörld\n日本語\n";
  }
  CHECK(fs::exists(file));
  CHECK(fs::file_size(file) == std::string("héllo wörld\n日本語\n").size());
  CHECK(file.string() == "データ/サブ😀/ファイル.txt");
  CHECK(file.filename().string() == "ファイル.txt");
  CHECK(file.extension().string() == ".txt");
  CHECK(file.stem().string() == "ファイル");
  CHECK(file.parent_path().filename().string() == "サブ😀");
  {
    std::ifstream in(file);
    std::string l1, l2;
    std::getline(in, l1);
    std::getline(in, l2);
    CHECK(l1 == "héllo wörld" && l2 == "日本語");
  }
  fs::path moved = dir / "переименован.txt";
  fs::rename(file, moved);
  CHECK(!fs::exists(file) && fs::exists(moved));
  fs::copy_file(moved, dir / "コピー.txt");
  fs::create_symlink("переименован.txt", dir / "リンク");
  CHECK(fs::read_symlink(dir / "リンク").string() == "переименован.txt");
  std::vector<std::string> names;
  for (const auto& e : fs::directory_iterator(dir)) names.push_back(e.path().filename().string());
  std::sort(names.begin(), names.end());
  CHECK(names.size() == 3);
  std::vector<std::string> want = {"コピー.txt", "リンク", "переименован.txt"};
  std::sort(want.begin(), want.end());
  CHECK(names == want);
  std::size_t count = 0;
  for (const auto& e : fs::recursive_directory_iterator("データ")) { (void)e; ++count; }
  CHECK(count == 4);   // サブ😀 and the three files in it
  CHECK(fs::remove_all("データ") == 5);
  CHECK(!fs::exists("データ"));
  std::string s = "日本語";
  CHECK(s.size() == 9);
  std::u16string u16 = u"日本語😀";
  CHECK(u16.size() == 5);   // the emoji is a surrogate pair
  std::u32string u32 = U"日本語😀";
  CHECK(u32.size() == 4);
  std::ostringstream os;
  os << s << " " << "é";
  CHECK(os.str() == "日本語 é");
  std::cout << (failures ? "FAILED" : "ok") << "\n";
  return failures != 0;
}
