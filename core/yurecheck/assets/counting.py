from yurecheck.assets.avatar import Avatar
from yurecheck.assets.census import Body, Counts


def counted(found: Avatar) -> Body:
    skinned = {index for worn in found.worn for index in worn.bones}
    swayed = {index for strand in found.strands for index in strand.bones}
    hits = {hit for strand in found.strands for hit in strand.hits}
    checks = sum(len(strand.bones) * len(set(strand.hits)) for strand in found.strands)
    return Body(len(skinned), Counts(len(found.strands), len(swayed), len(hits), checks))
