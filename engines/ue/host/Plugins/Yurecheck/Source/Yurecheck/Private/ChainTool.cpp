#include "ChainTool.h"

#include "yurecheck/pose.hpp"

#include <algorithm>
#include <stdexcept>
#include <string>

namespace yurecheck::unreal {

namespace {

constexpr double GRAVITY_M = 9.81;

}

FTransform rest(const ChainJoint &found) {
    return engine(to_unreal({.position = found.joint.translation, .rotation = found.joint.rotation}));
}

std::size_t driver(const Job &job) {
    if (job.chain.empty()) {
        throw std::invalid_argument("関節が無い。直し方: 鎖の関節を根元から順に渡す");
    }
    const std::int32_t first = job.bones.at(job.chain.front().bone).parent;
    std::int32_t parent = first;
    for (const ChainJoint &found : job.chain) {
        if (parent < 0 || job.bones.at(found.bone).parent != parent) {
            throw std::invalid_argument(job.tool +
                                        " の鎖が1本につながっていないか、根元の骨に親が無い。"
                                        "直し方: 親の骨の下の、枝分かれの無い鎖を1本だけ、根元から順に渡す");
        }
        parent = static_cast<std::int32_t>(found.bone);
    }
    return static_cast<std::size_t>(first);
}

const Joint &shared(const std::vector<ChainJoint> &chain) {
    const Joint &first = chain.front().joint;
    if (!std::ranges::all_of(chain, [&first](const ChainJoint &found) {
            const Joint &own = found.joint;
            return own.stiffness == first.stiffness && own.gravity_power == first.gravity_power &&
                   own.gravity_dir == first.gravity_dir && own.drag_force == first.drag_force;
        })) {
        throw std::invalid_argument("この道具は、剛性・重力・減衰を鎖に1組しか持てない。"
                                    "直し方: 鎖の全部の関節に同じ値を渡す");
    }
    return first;
}

FVector gravity(const Joint &joint) {
    const Rigid down = {.position = joint.gravity_dir, .rotation = {0.0, 0.0, 0.0, 1.0}};
    return engine(to_unreal(down)).GetTranslation() * joint.gravity_power * GRAVITY_M;
}

void retune(std::vector<ChainJoint> &chain, std::size_t bone, const Joint &joint) {
    const auto found = std::ranges::find(chain, bone, &ChainJoint::bone);
    if (found == chain.end()) {
        throw std::invalid_argument("つまみの骨 " + std::to_string(bone) +
                                    " が鎖に無い。直し方: 鎖の関節の骨の番号を書く");
    }
    found->joint = joint;
}

void settle(BoneRig &rig, std::size_t driver, const std::vector<ChainJoint> &chain,
            const TArray<FBoneTransform> &moved) {
    if (moved.Num() != static_cast<int32>(chain.size())) {
        throw std::runtime_error("道具の返した骨の数が鎖と違う。"
                                 "直し方: 鎖に先端までの骨を全部書き、道具のコンソール変数を既定に戻す");
    }
    FTransform parent = engine(rig.world(driver));
    for (const FBoneTransform &found : moved) {
        rig.place(found.BoneIndex.GetInt(), plain(found.Transform.GetRelativeTransform(parent)));
        parent = found.Transform;
    }
}

}
