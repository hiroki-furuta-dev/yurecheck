cmake_minimum_required(VERSION 3.28)
project(yurecheck_native LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_CXX_SCAN_FOR_MODULES OFF)

if(MSVC)
    add_compile_options(/fp:precise)
else()
    add_compile_options(-ffp-contract=off)
endif()

add_library(yurecheck_coordinates STATIC src/coordinates.cpp)
target_include_directories(yurecheck_coordinates PUBLIC include)

add_library(yurecheck_reference STATIC src/ribbon.cpp)
target_include_directories(yurecheck_reference PUBLIC include)

enable_testing()

add_executable(coordinates_test tests/coordinates_test.cpp)
target_link_libraries(coordinates_test PRIVATE yurecheck_coordinates)

add_test(NAME UEからの変換はcmをmにし左右前後の非対称の目印が正準と一致する COMMAND coordinates_test unreal_markers)
add_test(NAME UEからの変換は鏡映で行列式が負になる COMMAND coordinates_test unreal_is_mirror)
add_test(NAME 鏡映の変換では巻き順を反転し閉じた四面体の体積が正 COMMAND coordinates_test mirror_reverses_winding)
add_test(NAME 鏡映の変換で位置だけを写すと四面体の体積が負になる COMMAND coordinates_test mirror_without_reversal)
add_test(NAME 鏡映でない変換では巻き順を変えない COMMAND coordinates_test rotation_keeps_winding)
add_test(NAME 知らない名前のテストは失敗にする COMMAND coordinates_test unknown_case_fails)

set(VECTORS ${CMAKE_CURRENT_SOURCE_DIR}/../vectors)

add_executable(ribbon_test tests/ribbon_test.cpp tests/vector_file.cpp)
target_link_libraries(ribbon_test PRIVATE yurecheck_reference)

add_test(NAME 参照の布の計算はPythonのゴールデンの試験ベクトルと一致する_自由落下 COMMAND ribbon_test matches ${VECTORS}/ribbon_falling.vectors)
add_test(NAME 参照の布の計算はPythonのゴールデンの試験ベクトルと一致する_ピンが動いて球に当たる布 COMMAND ribbon_test matches ${VECTORS}/ribbon_swinging.vectors)
add_test(NAME 参照の布の計算はPythonのゴールデンの試験ベクトルと一致する_向きの決まらない場合の規則 COMMAND ribbon_test matches ${VECTORS}/ribbon_cornered.vectors)
add_test(NAME 試験ベクトルの答えが1ビット違えば一致しないと判定する COMMAND ribbon_test detects_mismatch ${VECTORS}/ribbon_swinging.vectors)
add_test(NAME ピンの位置が足りなければ布を計算しない COMMAND ribbon_test rejects_missing_pin ${VECTORS}/ribbon_swinging.vectors)
add_test(NAME ピンでない頂点へのピンの位置は受け付けない COMMAND ribbon_test rejects_stray_pin ${VECTORS}/ribbon_swinging.vectors)
add_test(NAME 頂点の数が合わない状態は布を計算しない COMMAND ribbon_test rejects_count_mismatch ${VECTORS}/ribbon_swinging.vectors)
add_test(NAME 形式の版が違う試験ベクトルは読まない COMMAND ribbon_test rejects_other_format ${VECTORS}/ribbon_falling.vectors)
