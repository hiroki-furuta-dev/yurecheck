cmake_minimum_required(VERSION 3.28)
project(yurecheck_native LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_CXX_SCAN_FOR_MODULES OFF)

add_library(yurecheck_coordinates STATIC src/coordinates.cpp)
target_include_directories(yurecheck_coordinates PUBLIC include)

enable_testing()

add_executable(coordinates_test tests/coordinates_test.cpp)
target_link_libraries(coordinates_test PRIVATE yurecheck_coordinates)

add_test(NAME UEからの変換はcmをmにし左右前後の非対称の目印が正準と一致する COMMAND coordinates_test unreal_markers)
add_test(NAME UEからの変換は鏡映で行列式が負になる COMMAND coordinates_test unreal_is_mirror)
add_test(NAME 鏡映の変換では巻き順を反転し閉じた四面体の体積が正 COMMAND coordinates_test mirror_reverses_winding)
add_test(NAME 鏡映の変換で位置だけを写すと四面体の体積が負になる COMMAND coordinates_test mirror_without_reversal)
add_test(NAME 鏡映でない変換では巻き順を変えない COMMAND coordinates_test rotation_keeps_winding)
add_test(NAME 知らない名前のテストは失敗にする COMMAND coordinates_test unknown_case_fails)
