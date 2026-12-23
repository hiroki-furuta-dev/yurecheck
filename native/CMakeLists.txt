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

add_library(yurecheck_bone STATIC src/bone.cpp)
target_include_directories(yurecheck_bone PUBLIC include)

add_executable(bone_test tests/bone_test.cpp tests/bone_vector_file.cpp)
target_link_libraries(bone_test PRIVATE yurecheck_bone)

add_test(NAME 参照の骨の計算はPythonのゴールデンの試験ベクトルと一致する_動く親に付いて球とカプセルに当たる鎖 COMMAND bone_test matches ${VECTORS}/bone_swaying.vectors)
add_test(NAME 参照の骨の計算はPythonのゴールデンの試験ベクトルと一致する_center空間 COMMAND bone_test matches ${VECTORS}/bone_centered.vectors)
add_test(NAME 参照の骨の計算はPythonのゴールデンの試験ベクトルと一致する_真反対の向きへの回転 COMMAND bone_test matches ${VECTORS}/bone_opposite.vectors)
add_test(NAME 参照の骨の計算はPythonのゴールデンの試験ベクトルと一致する_先端が関節に重なった場合 COMMAND bone_test matches ${VECTORS}/bone_collapsed.vectors)
add_test(NAME 参照の骨の計算はPythonのゴールデンの試験ベクトルと一致する_長さ0の骨 COMMAND bone_test matches ${VECTORS}/bone_zero_length.vectors)
add_test(NAME 参照の骨の計算はPythonのゴールデンの試験ベクトルと一致する_先端がコライダーの中心に重なった場合 COMMAND bone_test matches ${VECTORS}/bone_buried.vectors)
add_test(NAME 骨の回転の答えが1ビット違えば一致しないと判定する COMMAND bone_test detects_rotation_mismatch ${VECTORS}/bone_swaying.vectors)
add_test(NAME 骨の関節の位置の答えが1ビット違えば一致しないと判定する COMMAND bone_test detects_position_mismatch ${VECTORS}/bone_swaying.vectors)
add_test(NAME 骨の先端の答えが1ビット違えば一致しないと判定する COMMAND bone_test detects_tail_mismatch ${VECTORS}/bone_swaying.vectors)
add_test(NAME 骨の最初の先端はrestの姿勢の子の関節の位置 COMMAND bone_test starts_from_rest ${VECTORS}/bone_zero_length.vectors)
add_test(NAME 先端の数が関節と合わなければ骨を計算しない COMMAND bone_test rejects_tail_count ${VECTORS}/bone_swaying.vectors)
add_test(NAME 関節の無い鎖は計算しない COMMAND bone_test rejects_empty_chain ${VECTORS}/bone_swaying.vectors)
add_test(NAME 布の試験ベクトルは骨として読まない COMMAND bone_test rejects_other_kind ${VECTORS}/ribbon_falling.vectors)
