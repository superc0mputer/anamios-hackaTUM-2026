#pragma once

#include "CoreMinimal.h"

class AActor;

/**
 * Visible signs of illness on skin and eyes (#34), from the case's presentation.visible_signs, the
 * debug panel or the conversation. Each sign has a strength from 0 to 1:
 *
 *   pale       less colour, slightly lighter skin
 *   jaundice   yellow skin and yellow sclera
 *   cyanosis   dusky, bluish-grey skin and bluish lips
 *   flushed    redder skin, red cheeks and nose
 *   sweaty     glossier skin, sweat beads on the forehead and above the upper lip
 *   red_eyes   red lid rims, bloodshot sclera
 *   tired      dark circles under the eyes, greyer skin, slightly red eyes
 *   tears      red lid rims and nose, wet lower lid, wet tracks down the cheeks
 *
 * Skin and eye colour use the MetaHuman's own material parameters ("... Post-Bake" on skin, "Sclera
 * ..." on the eyes, "Opacity" on the lacrimal fluid) through dynamic material instances. Local colour
 * (lid rims, dark circles, cheeks, nose, lips, tear streaks, bead glints) comes from M_TintDecal; bead
 * and tear shapes from M_SweatDecal and M_TearDecal, which only change the surface shape (decals that
 * wrote roughness left white marks). All three come from signs_assets.py (build_scene.py); without
 * them only the material changes show. Each call starts from the original values, so signs can be
 * changed or removed at any time. Tuned with -VIPShots on Walter, Trey and Sunita (2026-11-29).
 *
 * Testing: -VIPSweatMat= / -VIPTearMat= swap the bead and tear decal materials, -VIPSweatBeads= /
 * -VIPTearTrack= set their strength; the "mat=" and "dumpmat" steps set or list material parameters.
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

	/**
	 * Testing: sets one material parameter on every patient material that has it, e.g.
	 * "Basecolor Global Saturation Post-Bake@0.3" or "Sclera Color Multiply@1:0.5:0.5" (a colour).
	 * Lasts until the signs change. Returns the number of materials changed.
	 */
	int32 SetParameter(AActor& Patient, const FString& Spec);

	/** Testing: logs every scalar and vector parameter of the skin, eye and lacrimal materials. */
	void DumpParameters(AActor& Patient);
}
