#include "yurecheck/reference_tool.hpp"

#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/job.hpp"
#include "yurecheck/pose.hpp"
#include "yurecheck/reference.hpp"
#include "yurecheck/rig.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace yurecheck {

namespace {

constexpr yrc_rigid IDENTITY = {
    .position = {.x = 0.0, .y = 0.0, .z = 0.0},
    .rotation = {.x = 0.0, .y = 0.0, .z = 0.0, .w = 1.0},
};

yrc_vec3 plain(const Vec3 &value) { return {.x = value.x, .y = value.y, .z = value.z}; }

yrc_quat plain(const Quat &value) { return {.x = value.x, .y = value.y, .z = value.z, .w = value.w}; }

yrc_joint plain(const Joint &value) {
    return {
        .translation = plain(value.translation),
        .rotation = plain(value.rotation),
        .hit_radius = value.hit_radius,
        .stiffness = value.stiffness,
        .gravity_power = value.gravity_power,
        .gravity_dir = plain(value.gravity_dir),
        .drag_force = value.drag_force,
    };
}

std::string problem(std::int32_t status) {
    switch (status) {
    case YRC_INVALID_ARGUMENT:
        return "引数が合わない。直し方: 配列の数と関節の番号を、生成したときの鎖に合わせる";
    case YRC_ABI_MISMATCH:
        return "ABI の版が違う。直し方: 版 " + std::to_string(YRC_ABI_MAJOR) +
               " の DLL を、この受け口と同じ commit から作り直す";
    default:
        return "DLL の中で失敗した。直し方: 同じ入力を ctest で流して原因を調べる";
    }
}

std::size_t driver(const Job &job) {
    if (job.chain.empty()) {
        throw std::invalid_argument("関節が無い。直し方: 鎖の関節を根元から順に渡す");
    }
    const std::int32_t parent = job.bones.at(job.chain.front().bone).parent;
    if (parent < 0) {
        throw std::invalid_argument("鎖の根元の骨に親が無い。直し方: 動きを受ける親の骨の下に鎖を置く");
    }
    return static_cast<std::size_t>(parent);
}

yrc_bone *created(const std::vector<ChainJoint> &chain) {
    std::vector<yrc_joint> joints;
    std::ranges::transform(chain, std::back_inserter(joints),
                           [](const ChainJoint &found) { return plain(found.joint); });
    yrc_bone *made = nullptr;
    confirm_reference(yrc_bone_create(YRC_ABI_MAJOR, joints.data(), static_cast<std::uint32_t>(joints.size()), &made));
    return made;
}

}

void ReferenceDeleter::operator()(yrc_bone *bone) const { yrc_bone_destroy(bone); }

void confirm_reference(std::int32_t status) {
    if (status != YRC_OK) {
        throw std::runtime_error("参照の DLL が " + std::to_string(status) + " を返した。" + problem(status));
    }
}

ReferenceTool::ReferenceTool(Rig &rig, const Job &job)
    : rig_(&rig), chain_(job.chain), driver_(driver(job)), bone_(created(chain_)) {}

void ReferenceTool::reset() {
    const yrc_frame given = frame();
    confirm_reference(yrc_bone_reset(bone_.get(), &given));
    write();
}

void ReferenceTool::adjust(std::size_t bone, const Joint &joint) {
    const auto found = std::ranges::find(chain_, bone, &ChainJoint::bone);
    if (found == chain_.end()) {
        throw std::invalid_argument("つまみの骨 " + std::to_string(bone) +
                                    " が鎖に無い。直し方: 鎖の関節の骨の番号を書く");
    }
    const yrc_joint given = plain(joint);
    const auto index = static_cast<std::uint32_t>(std::distance(chain_.begin(), found));
    confirm_reference(yrc_bone_set_joint(bone_.get(), index, &given));
}

double ReferenceTool::advance(double dt) {
    const yrc_frame given = frame();
    confirm_reference(yrc_bone_step(bone_.get(), &given, dt, nullptr, 0));
    write();
    return dt;
}

yrc_frame ReferenceTool::frame() const {
    const Rigid world = from_unreal(rig_->world(driver_));
    return {
        .driver = {.position = plain(world.position), .rotation = plain(world.rotation)},
        .center = IDENTITY,
    };
}

void ReferenceTool::write() {
    std::vector<yrc_quat> rotations(chain_.size());
    std::vector<yrc_vec3> positions(chain_.size());
    std::vector<yrc_vec3> tails(chain_.size());
    const auto joints = static_cast<std::uint32_t>(chain_.size());
    confirm_reference(yrc_bone_read(bone_.get(), rotations.data(), positions.data(), joints, tails.data(), joints - 1));
    for (std::size_t index = 0; index < chain_.size(); ++index) {
        const ChainJoint &found = chain_.at(index);
        const yrc_quat &turn = rotations.at(index);
        rig_->place(found.bone, to_unreal({
                                    .position = found.joint.translation,
                                    .rotation = {.x = turn.x, .y = turn.y, .z = turn.z, .w = turn.w},
                                }));
    }
}

}
