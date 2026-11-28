#pragma once

#include "CoreMinimal.h"

class AActor;

/**
 * Visible signs of illness on skin and eyes (#34), from the case's presentation.visible_signs, the
 * debug panel or the conversation. Each sign has a strength from 0 to 1:
 *
 *   pale       less colour, slightly lighter skin
 *   jaundice   yellow skin and yellow sclera
 *   cyanosis   dusky, bluish-grey skin (the skin material has no separate lip colour)
 *   flushed    redder, more saturated skin
 *   sweaty     glossy skin, plus sweat beads on the forehead and upper lip (decals)
 *   red_eyes   bloodshot sclera
 *   tired      slightly bloodshot eyes, greyer skin
 *   tears      wet, reddened eyes with a brighter tear line, plus tear tracks on the cheeks (decals)
 *
 * Works on the MetaHuman's own material parameters ("... Post-Bake" on skin, "Sclera Color Multiply"
 * on the eyes, "Opacity" on the lacrimal fluid) through dynamic material instances, so nothing needs
 * rebuilding. Each call starts from the original material values, so signs can be changed or removed
 * at any time. The bead and tear decals need M_SweatDecal and M_TearDecal from build_scene.py; without
 * them only the material changes show.
 */
namespace VIPSigns
{
	/** Each listed sign at the same strength. */
	void Apply(AActor& Patient, const TArray<FString>& Signs, float Strength = 1.0f);

	/** Sign name to strength 0 to 1; missing signs are off. */
	void Apply(AActor& Patient, const TMap<FString, float>& Strengths);

	/** True for the names above. */
	bool IsKnown(const FString& Sign);

	/** The names above, in a stable order. */
	const TArray<FString>& Names();
}
