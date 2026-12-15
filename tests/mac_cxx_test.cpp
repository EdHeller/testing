// C++ self-test for the macOS targets, above all "macOS Intel, OS X 10.8+": it uses the parts of libc++ that were
// changed for old macOS (the clocks, std::filesystem's remove_all, permissions and last_write_time) and the parts that
// need the system's help (exceptions, threads, thread_local, locales, iostreams). Prints one line per area and
// "N checks, M failed" at the end; the exit status is the number of failures.
#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <functional>
#include <future>
#include <iostream>
#include <locale>
#include <map>
#include <memory>
#include <mutex>
#include <numeric>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>
#include <sys/utsname.h>
#include <unistd.h>

// OS X 10.6 has no thread-local storage (it came in 10.7): built by clang with a 10.6 minimum, the thread_local checks are
// left out. GCC (the PowerPC toolchain) keeps thread_local in its own emulation, on pthread keys, which any version has.
#if defined(__APPLE__) && defined(__clang__) && defined(__ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__) && \
    __ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__ < 1070
#define NO_THREAD_LOCAL 1
#endif

static int checks, failed, area_failed;
#define CHECK(cond)                                                              \
  do {                                                                           \
    ++checks;                                                                    \
    if (!(cond)) { ++failed; ++area_failed; std::printf("\n    FAILED line %d: %s", __LINE__, #cond); } \
  } while (0)
static void area(const char *name) { area_failed = 0; std::printf("  %-28s", name); std::fflush(stdout); }
static void end() { std::printf("%s\n", area_failed ? "" : "ok"); }

static void test_containers() {
  area("containers and algorithms");
  std::vector<int> v(100);
  std::iota(v.begin(), v.end(), 1);
  CHECK(std::accumulate(v.begin(), v.end(), 0) == 5050);
  std::sort(v.begin(), v.end(), std::greater<int>());
  CHECK(v.front() == 100 && v.back() == 1);
  std::map<std::string, int> m{{"b", 2}, {"a", 1}};
  CHECK(m.begin()->first == "a");
  std::unordered_map<int, std::string> u;
  for (int i = 0; i < 1000; i++) u[i] = std::to_string(i);
  CHECK(u.size() == 1000 && u[777] == "777");
  auto p = std::make_shared<std::string>("shared");
  std::weak_ptr<std::string> w = p;
  CHECK(w.lock() && *w.lock() == "shared");
  p.reset();
  CHECK(w.expired());
  end();
}

struct Boom : std::runtime_error { int code; Boom(int c) : std::runtime_error("boom"), code(c) {} };
static int destroyed;
struct Guard { ~Guard() { destroyed++; } };
static void thrower(int depth) { Guard g; if (depth == 0) throw Boom(42); thrower(depth - 1); }

static void test_exceptions() {
  area("exceptions");
  destroyed = 0;
  try { thrower(5); CHECK(false); } catch (const Boom &b) { CHECK(b.code == 42 && std::string(b.what()) == "boom"); }
  CHECK(destroyed == 6);
  try { std::vector<int>().at(3); CHECK(false); } catch (const std::out_of_range &) { CHECK(true); }
  std::exception_ptr ep;
  try { throw std::logic_error("saved"); } catch (...) { ep = std::current_exception(); }
  try { std::rethrow_exception(ep); } catch (const std::logic_error &e) { CHECK(std::string(e.what()) == "saved"); }
  try { (void)std::stoi("x"); CHECK(false); } catch (const std::invalid_argument &) { CHECK(true); }
  end();
}

#ifndef NO_THREAD_LOCAL
static thread_local int tls_counter = 0;
struct TlsDtor { ~TlsDtor() { ++*hits; } std::atomic<int> *hits = nullptr; };
#endif

static void test_threads() {
  area("threads and thread_local");
#ifndef NO_THREAD_LOCAL
  std::atomic<int> sum{0};
  std::vector<std::thread> ts;
  for (int t = 0; t < 4; t++)
    ts.emplace_back([&sum, t] { for (int i = 0; i < 1000; i++) { tls_counter++; } sum += tls_counter + t; });
  for (auto &t : ts) t.join();
  CHECK(sum == 4000 + 6);
  CHECK(tls_counter == 0);
  std::atomic<int> hits{0};
  std::thread([&hits] { thread_local TlsDtor d; d.hits = &hits; }).join();
  CHECK(hits == 1);
#else
  std::printf("[no thread_local before 10.7] ");
  std::atomic<int> sum{0};
  std::vector<std::thread> ts;
  for (int t = 0; t < 4; t++) ts.emplace_back([&sum, t] { for (int i = 0; i < 1000; i++) sum++; sum += t; });
  for (auto &t : ts) t.join();
  CHECK(sum == 4000 + 6);
#endif
  std::mutex mu; std::condition_variable cv; bool ready = false; int got = 0;
  std::thread producer([&] { std::lock_guard<std::mutex> l(mu); got = 7; ready = true; cv.notify_one(); });
  { std::unique_lock<std::mutex> l(mu); cv.wait(l, [&] { return ready; }); }
  producer.join();
  CHECK(got == 7);
  auto f = std::async(std::launch::async, [] { return 6 * 7; });
  CHECK(f.get() == 42);
  { std::unique_lock<std::mutex> l(mu); CHECK(!cv.wait_for(l, std::chrono::milliseconds(20), [] { return false; })); }
  end();
}

static void test_clocks() {
  area("clocks");
  using namespace std::chrono;
  auto s0 = steady_clock::now();
  std::this_thread::sleep_for(milliseconds(50));
  auto ms = duration_cast<milliseconds>(steady_clock::now() - s0).count();
  CHECK(ms >= 45 && ms < 2000);
  auto now = system_clock::to_time_t(system_clock::now());
  CHECK(now > 1700000000);  // after November 2023
  CHECK(std::llabs((long long)(now - time(nullptr))) <= 2);
  auto h0 = high_resolution_clock::now();
  CHECK(high_resolution_clock::now() >= h0);
  end();
}

static void test_strings_streams() {
  area("strings, streams, regex");
  std::ostringstream os;
  os << 42 << ' ' << 3.5 << ' ' << std::hex << 255;
  CHECK(os.str() == "42 3.5 ff");
  std::istringstream is("7 8.25 word");
  int i; double d; std::string w;
  is >> i >> d >> w;
  CHECK(i == 7 && d == 8.25 && w == "word");
  CHECK(std::to_string(-12) == "-12" && std::stod("2.5e3") == 2500);
  std::regex re("([a-z]+)-([0-9]+)");
  std::smatch sm;
  std::string text = "item-123";
  CHECK(std::regex_match(text, sm, re) && sm[1] == "item" && sm[2] == "123");
  CHECK(std::toupper('q', std::locale::classic()) == 'Q');
  // wide conversions (codecvt<wchar_t>: mbsnrtowcs_l and wcsnrtombs_l, which the OS X 10.6+ target brings along itself)
  auto &cv = std::use_facet<std::codecvt<wchar_t, char, std::mbstate_t>>(std::locale::classic());
  std::mbstate_t st{};
  const char *from = "abc", *fnext = nullptr;
  wchar_t wto[8] = {};
  wchar_t *wnext = nullptr;
  CHECK(cv.in(st, from, from + 3, fnext, wto, wto + 8, wnext) == std::codecvt_base::ok && wnext - wto == 3 && wto[2] == L'c');
  std::mbstate_t st2{};
  const wchar_t *wfrom = L"xyz", *wfnext = nullptr;
  char to[8] = {};
  char *tnext = nullptr;
  CHECK(cv.out(st2, wfrom, wfrom + 3, wfnext, to, to + 8, tnext) == std::codecvt_base::ok && tnext - to == 3 && std::string(to, 3) == "xyz");
  std::wostringstream wos;
  wos << L"w" << 42;
  CHECK(wos.str() == L"w42");
  end();
}

static void test_filesystem() {
  area("std::filesystem");
  namespace fs = std::filesystem;
  std::error_code ec;
  fs::path base = fs::temp_directory_path(ec) / ("mac_cxx_test_" + std::to_string(getpid()));
  CHECK(!ec);
  fs::remove_all(base, ec);
  CHECK(fs::create_directories(base / "a" / "b", ec) && !ec);
  { std::ofstream(base / "a" / "b" / "f.txt") << "hello"; }
  { std::ofstream(base / "a" / "g.txt") << "x"; }
  CHECK(fs::file_size(base / "a" / "b" / "f.txt") == 5);
  int n = 0;
  for (auto &e : fs::recursive_directory_iterator(base)) { (void)e; n++; }
  CHECK(n == 4);
  fs::copy_file(base / "a" / "g.txt", base / "copy.txt", ec);
  CHECK(!ec && fs::exists(base / "copy.txt"));
  fs::rename(base / "copy.txt", base / "moved.txt", ec);
  CHECK(!ec && fs::exists(base / "moved.txt") && !fs::exists(base / "copy.txt"));
  fs::permissions(base / "moved.txt", fs::perms::owner_read | fs::perms::owner_write, ec);
  CHECK(!ec && (fs::status(base / "moved.txt").permissions() & fs::perms::all) == (fs::perms::owner_read | fs::perms::owner_write));
  auto t = fs::file_time_type::clock::now() - std::chrono::hours(48);
  fs::last_write_time(base / "moved.txt", t, ec);
  CHECK(!ec);
  auto back = fs::last_write_time(base / "moved.txt", ec);
  CHECK(!ec && std::chrono::abs(back - t) < std::chrono::seconds(2));
  auto removed = fs::remove_all(base, ec);
  CHECK(!ec && removed == 6 && !fs::exists(base));
  end();
}

int main() {
  struct utsname u;
  uname(&u);
  std::printf("mac_cxx_test on %s %s (%s)\n", u.sysname, u.release, u.machine);
  test_containers();
  test_exceptions();
  test_threads();
  test_clocks();
  test_strings_streams();
  test_filesystem();
  std::cout << checks << " checks, " << failed << " failed" << std::endl;
  return failed;
}
