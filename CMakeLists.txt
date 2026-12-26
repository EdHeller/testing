cmake_minimum_required(VERSION 3.16)
project(coropata_port C)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE RelWithDebInfo)
endif()
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
  # -fwrapv: the original fixed-point code relies on two's-complement wraparound.
  add_compile_options(-Wall -Wextra -Wno-unused-parameter -fwrapv)
endif()

# --- physics: fixed-point Box2D 2.0.1 port (no SDL dependency) ---
file(GLOB PHYS_SRC CONFIGURE_DEPENDS src/fx.c src/b2/*.c)
add_library(corophys STATIC ${PHYS_SRC})
target_include_directories(corophys PUBLIC src)

# --- assets: pack/huffman/img/csv/stage (no SDL dependency) ---
file(GLOB ASSET_SRC CONFIGURE_DEPENDS src/assets/*.c src/assets/wma/*.c)
add_library(coroassets STATIC ${ASSET_SRC})
target_include_directories(coroassets PUBLIC src)
if(UNIX)
  target_link_libraries(coroassets PUBLIC m)   # the WMA decoder
endif()

# --- game: part definitions, world setup, simulation (no SDL dependency) ---
file(GLOB GAME_SRC CONFIGURE_DEPENDS src/game/*.c)
add_library(corogame STATIC ${GAME_SRC})
target_include_directories(corogame PUBLIC src)
target_link_libraries(corogame PUBLIC corophys coroassets)
if(UNIX)
  target_link_libraries(corogame PUBLIC m)
endif()

# --- app: SDL3 front-end (player + level editor) ---
find_package(SDL3 CONFIG QUIET)
if(NOT SDL3_FOUND)
  list(APPEND CMAKE_PREFIX_PATH ${CMAKE_SOURCE_DIR}/third_party/sdl3-install)
  find_package(SDL3 CONFIG QUIET)
endif()
if(SDL3_FOUND)
  file(GLOB APP_SRC CONFIGURE_DEPENDS src/app/*.c)
  if(APP_SRC)
    if(ANDROID)
      # SDL's Android activity loads the game as libmain.so
      add_library(main SHARED ${APP_SRC})
      target_link_libraries(main PRIVATE corogame SDL3::SDL3)
    else()
      add_executable(coropata ${APP_SRC})
      target_link_libraries(coropata PRIVATE corogame SDL3::SDL3)
    endif()
  endif()
else()
  message(WARNING "SDL3 not found: only libraries and tests will be built")
endif()

# an Android build is the game alone (android/build.sh packs it in an APK)
if(ANDROID)
  return()
endif()

# --- tests: every tests/*.c is its own executable (no SDL) ---
enable_testing()
file(GLOB TEST_SRC CONFIGURE_DEPENDS tests/*.c)
foreach(t ${TEST_SRC})
  get_filename_component(n ${t} NAME_WE)
  add_executable(${n} ${t})
  target_link_libraries(${n} PRIVATE corogame)
  add_test(NAME ${n} COMMAND ${n})
endforeach()
# every stage (digest traces), replayed from the recorded Box2D calls
add_test(NAME test_golden_stages COMMAND test_golden --stages)
# the same stages built by the game code from the user's own stage files;
# both pass as skipped when CORO_GAME_DIR is not set
add_test(NAME test_golden_sim COMMAND test_golden --sim)
add_test(NAME test_golden_sim_stages COMMAND test_golden --sim --stages)

# --- tools: coroextract (list/unpack the user's installed data) ---
add_executable(coroextract tools/coroextract.c)
target_link_libraries(coroextract PRIVATE coroassets)

# --- tools: corotextmod (adds spaces to the install's English stage text) ---
add_executable(corotextmod tools/corotextmod.c)
target_link_libraries(corotextmod PRIVATE coroassets)

# --- tools: corosolve (plays stages headlessly, logs clearing placements) ---
add_executable(corosolve tools/corosolve.c)
find_package(Threads REQUIRED)
target_link_libraries(corosolve PRIVATE corogame Threads::Threads)

# --- tools: corowatch (Windows: shows part positions in the running original game) ---
add_executable(corowatch tools/corowatch.c tools/corowatch_names.c)
target_link_libraries(corowatch PRIVATE corogame)
if(WIN32)
  target_link_libraries(corowatch PRIVATE winmm)   # timeBeginPeriod for --log
endif()

# --- tools: corocheck (replays a corowatch --log run in the port and compares) ---
add_executable(corocheck tools/corocheck.c)
target_link_libraries(corocheck PRIVATE corogame)
