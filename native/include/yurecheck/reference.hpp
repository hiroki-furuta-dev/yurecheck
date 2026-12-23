#pragma once

#include <cstdint>

#ifdef _WIN32
#ifdef YRC_BUILDING
#define YRC_API __declspec(dllexport)
#else
#define YRC_API __declspec(dllimport)
#endif
#else
#define YRC_API __attribute__((visibility("default")))
#endif

inline constexpr std::uint32_t YRC_ABI_MAJOR = 1;
inline constexpr std::int32_t YRC_OK = 0;
inline constexpr std::int32_t YRC_INVALID_ARGUMENT = 1;
inline constexpr std::int32_t YRC_ABI_MISMATCH = 2;
inline constexpr std::int32_t YRC_INTERNAL_ERROR = 3;

extern "C" {

struct yrc_vec3 {
    double x;
    double y;
    double z;
};

struct yrc_quat {
    double x;
    double y;
    double z;
    double w;
};

struct yrc_rigid {
    yrc_vec3 position;
    yrc_quat rotation;
};

struct yrc_joint {
    yrc_vec3 translation;
    yrc_quat rotation;
    double hit_radius;
    double stiffness;
    double gravity_power;
    yrc_vec3 gravity_dir;
    double drag_force;
};

struct yrc_frame {
    yrc_rigid driver;
    yrc_rigid center;
};

struct yrc_capsule {
    yrc_vec3 head;
    yrc_vec3 tail;
    double radius;
};

struct yrc_distance {
    std::uint32_t first;
    std::uint32_t second;
    double rest;
    double compliance;
};

struct yrc_sphere {
    yrc_vec3 center;
    double radius;
};

struct yrc_pin {
    std::uint32_t index;
    yrc_vec3 position;
};

struct yrc_bone;
struct yrc_ribbon;

YRC_API std::uint32_t yrc_abi_major();

YRC_API std::int32_t yrc_bone_create(std::uint32_t abi_major, const yrc_joint *joints, std::uint32_t joint_count,
                                     yrc_bone **out);
YRC_API std::int32_t yrc_bone_reset(yrc_bone *bone, const yrc_frame *frame);
YRC_API std::int32_t yrc_bone_restore(yrc_bone *bone, const yrc_vec3 *previous, const yrc_vec3 *current,
                                      std::uint32_t tail_count);
YRC_API std::int32_t yrc_bone_set_joint(yrc_bone *bone, std::uint32_t index, const yrc_joint *joint);
YRC_API std::int32_t yrc_bone_step(yrc_bone *bone, const yrc_frame *frame, double dt, const yrc_capsule *colliders,
                                   std::uint32_t collider_count);
YRC_API std::int32_t yrc_bone_read(const yrc_bone *bone, yrc_quat *rotations, yrc_vec3 *positions,
                                   std::uint32_t joint_count, yrc_vec3 *tails, std::uint32_t tail_count);
YRC_API void yrc_bone_destroy(yrc_bone *bone);

YRC_API std::int32_t yrc_ribbon_create(std::uint32_t abi_major, const double *inverse_mass,
                                       std::uint32_t particle_count, const yrc_distance *constraints,
                                       std::uint32_t constraint_count, const yrc_vec3 *gravity,
                                       std::uint32_t iterations, yrc_ribbon **out);
YRC_API std::int32_t yrc_ribbon_reset(yrc_ribbon *ribbon, const yrc_vec3 *positions, std::uint32_t particle_count);
YRC_API std::int32_t yrc_ribbon_step(yrc_ribbon *ribbon, double dt, const yrc_pin *pins, std::uint32_t pin_count,
                                     const yrc_sphere *spheres, std::uint32_t sphere_count);
YRC_API std::int32_t yrc_ribbon_read(const yrc_ribbon *ribbon, yrc_vec3 *positions, std::uint32_t particle_count);
YRC_API void yrc_ribbon_destroy(yrc_ribbon *ribbon);
}
