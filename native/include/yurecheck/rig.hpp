#pragma once

#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"

#include <cstddef>
#include <string>
#include <vector>

namespace yurecheck {

class ClothSource {
  public:
    ClothSource() = default;
    ClothSource(const ClothSource &) = delete;
    ClothSource(ClothSource &&) = delete;
    ClothSource &operator=(const ClothSource &) = delete;
    ClothSource &operator=(ClothSource &&) = delete;
    virtual ~ClothSource() = default;

    [[nodiscard]] virtual std::vector<std::string> solver_meshes() const = 0;
    [[nodiscard]] virtual std::vector<std::string> render_meshes() const = 0;
    [[nodiscard]] virtual std::vector<Vec3> solver_vertices(const std::string &mesh) const = 0;
    [[nodiscard]] virtual std::vector<Vec3> render_vertices(const std::string &mesh) const = 0;
};

class Rig {
  public:
    Rig() = default;
    Rig(const Rig &) = delete;
    Rig(Rig &&) = delete;
    Rig &operator=(const Rig &) = delete;
    Rig &operator=(Rig &&) = delete;
    virtual ~Rig() = default;

    [[nodiscard]] virtual std::size_t count() const = 0;
    [[nodiscard]] virtual Rigid local(std::size_t bone) const = 0;
    [[nodiscard]] virtual Rigid world(std::size_t bone) const = 0;
    virtual void place(std::size_t bone, const Rigid &local) = 0;
    [[nodiscard]] virtual std::vector<Vec3> vertices(const std::string &mesh) const = 0;
    [[nodiscard]] virtual const ClothSource *cloth() const { return nullptr; }
};

class SpringTool {
  public:
    SpringTool() = default;
    SpringTool(const SpringTool &) = delete;
    SpringTool(SpringTool &&) = delete;
    SpringTool &operator=(const SpringTool &) = delete;
    SpringTool &operator=(SpringTool &&) = delete;
    virtual ~SpringTool() = default;

    virtual void reset() = 0;
    virtual void adjust(std::size_t bone, const Joint &joint) = 0;
    [[nodiscard]] virtual double advance(double dt) = 0;
};

}
