/*
 * corowatch_names.c - part type names for corowatch, from the port's part
 * table. A file of its own because parts.h and windows.h both name PT_PEN.
 */
#include "game/parts.h"

bool corowatch_type_known(uint32_t type) { return type < PART_COUNT; }

const char *corowatch_type_name(uint32_t type)
{
    if (type >= PART_COUNT) return "?";
    const char *id = g_partInfo[type].id;
    return id && *id ? id : "?";
}
