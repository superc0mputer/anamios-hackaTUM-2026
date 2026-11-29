#include "VIPExpressions.h"

namespace
{
	// The recipes were tuned on top of the solver's idle face; at rest that face is faded out (closed
	// mouth), so the recipes alone need a little more to read at demo distance
	// The subsystem compresses the engine's intensity first (VIPSpeechSubsystem.cpp), so big values do not
	// saturate the controls. Eyelid controls (cheek raise, squint, widen, lid press) read much stronger than
	// brows and mouth corners, so they are kept low in the recipes below
	constexpr float RecipeGain = 2.0f;
	struct FControl
	{
		const TCHAR* Name; // without CTRL_expressions_; "L"/"R" are added unless Sided
		float Value;
		bool bSided = false;
	};

	// Values are at weight 1. Action units (AU) from the Facial Action Coding System.
	const TMap<FString, TArray<FControl>>& Recipes()
	{
		static const TMap<FString, TArray<FControl>> Table = {
			{TEXT("neutral"), {}},
			// Readable channels first: brows, mouth corners, lips and the nasolabial fold. Eyelid controls
			// (cheek raise, squint, widen, lid press) read far stronger than the others and are kept low:
			// at 2x they squeezed the eyes shut or made them stare.
			// AU6 cheek raise + AU12 lip corner pull: a real (Duchenne) smile reaches the eyes
			{TEXT("happy"), {{TEXT("eyeCheekRaise"), 0.25f}, {TEXT("mouthCornerPull"), 0.75f}, {TEXT("noseNasolabialDeepen"), 0.2f}}},
			// AU1 inner brow raise + AU4 slight brow lowering + AU15 lip corner depress, heavy lids
			{TEXT("sad"), {{TEXT("browRaiseIn"), 0.7f}, {TEXT("browDown"), 0.15f}, {TEXT("browLateral"), 0.2f},
				{TEXT("mouthCornerDepress"), 0.45f}, {TEXT("eyeRelax"), 0.3f}}},
			// AU1+2+4 raised and drawn-together brows + AU5 upper lid raise + AU20 lip stretch
			{TEXT("fear"), {{TEXT("browRaiseIn"), 0.65f}, {TEXT("browRaiseOuter"), 0.45f}, {TEXT("browLateral"), 0.45f},
				{TEXT("eyeWiden"), 0.4f}, {TEXT("eyeUpperLidUp"), 0.15f}, {TEXT("mouthStretch"), 0.3f}}},
			// AU9 nose wrinkle + AU10 upper lip raise + AU4
			{TEXT("disgust"), {{TEXT("noseWrinkle"), 0.5f}, {TEXT("mouthUpperLipRaise"), 0.15f}, {TEXT("browDown"), 0.3f},
				{TEXT("noseNasolabialDeepen"), 0.3f}, {TEXT("mouthCornerDepress"), 0.15f}}},
			// AU4 lowered, drawn-together brows + AU7 lid tightener (light) + AU23/24 tightened, pressed lips
			{TEXT("anger"), {{TEXT("browDown"), 0.8f}, {TEXT("browLateral"), 0.55f}, {TEXT("eyeSquintInner"), 0.12f},
				{TEXT("eyeLidPress"), 0.08f}, {TEXT("noseWrinkle"), 0.1f}, {TEXT("mouthLipsTightenU"), 0.25f},
				{TEXT("mouthLipsTightenD"), 0.25f}, {TEXT("mouthLipsPress"), 0.2f}}},
			// AU1+2 raised brows + AU5 wide eyes (light) + AU26 slight jaw drop
			{TEXT("surprise"), {{TEXT("browRaiseIn"), 0.8f}, {TEXT("browRaiseOuter"), 0.85f}, {TEXT("eyeWiden"), 0.25f},
				{TEXT("eyeUpperLidUp"), 0.12f}, {TEXT("jawOpen"), 0.06f, true}}},
			// Heavy lids, slack corners
			{TEXT("boredom"), {{TEXT("eyeRelax"), 0.45f}, {TEXT("mouthCornerDepress"), 0.15f}}},
			// Slight, closed smile, steady eyes, lips together
			{TEXT("confidence"), {{TEXT("mouthCornerPull"), 0.3f}, {TEXT("eyeSquintInner"), 0.1f}, {TEXT("mouthLipsPress"), 0.1f}}},
			// One brow down, the other up
			{TEXT("confusion"), {{TEXT("browDownL"), 0.5f, true}, {TEXT("browRaiseOuterR"), 0.5f, true},
				{TEXT("browLateral"), 0.25f}, {TEXT("eyeSquintInner"), 0.1f}}},
			// Raised brows and a broad smile
			{TEXT("excitement"), {{TEXT("eyeWiden"), 0.15f}, {TEXT("browRaiseIn"), 0.4f}, {TEXT("browRaiseOuter"), 0.45f},
				{TEXT("eyeCheekRaise"), 0.2f}, {TEXT("mouthCornerPull"), 0.6f}}},
			// One-sided smile with one brow up
			{TEXT("playfulness"), {{TEXT("mouthCornerPullL"), 0.55f, true}, {TEXT("mouthCornerPullR"), 0.2f, true},
				{TEXT("eyeCheekRaise"), 0.15f}, {TEXT("browRaiseOuterL"), 0.35f, true}}},
		};
		return Table;
	}
}

void VIPExpressions::AddPain(float Weight, TMap<FString, float>& Out)
{
	if (Weight <= 0)
	{
		return;
	}
	static const FControl Pain[] = {
		{TEXT("browDown"), 0.6f}, {TEXT("browLateral"), 0.45f},                               // AU4
		{TEXT("eyeCheekRaise"), 0.45f}, {TEXT("eyeSquintInner"), 0.5f}, {TEXT("eyeLidPress"), 0.4f}, // AU6, AU7
		{TEXT("noseWrinkle"), 0.45f}, {TEXT("mouthUpperLipRaise"), 0.25f},                    // AU9, AU10
		{TEXT("eyeBlink"), 0.3f},                                                             // AU43, partly
		{TEXT("mouthStretch"), 0.15f},                                                        // grimace
	};
	for (const FControl& Control : Pain)
	{
		const FString Base = FString(TEXT("CTRL_expressions_")) + Control.Name;
		Out.FindOrAdd(Base + TEXT("L")) += Control.Value * Weight;
		Out.FindOrAdd(Base + TEXT("R")) += Control.Value * Weight;
	}
}

bool VIPExpressions::IsKnown(const FString& Emotion)
{
	return Recipes().Contains(Emotion.ToLower());
}

const TArray<FString>& VIPExpressions::Names()
{
	static const TArray<FString> All = [] {
		TArray<FString> Keys;
		Recipes().GetKeys(Keys);
		return Keys;
	}();
	return All;
}

void VIPExpressions::Add(const FString& Emotion, float Weight, TMap<FString, float>& Out)
{
	const TArray<FControl>* Recipe = Recipes().Find(Emotion.ToLower());
	if (!Recipe || Weight <= 0)
	{
		return;
	}
	for (const FControl& Control : *Recipe)
	{
		const FString Base = FString(TEXT("CTRL_expressions_")) + Control.Name;
		if (Control.bSided)
		{
			Out.FindOrAdd(Base) += Control.Value * Weight * RecipeGain;
			continue;
		}
		Out.FindOrAdd(Base + TEXT("L")) += Control.Value * Weight * RecipeGain;
		Out.FindOrAdd(Base + TEXT("R")) += Control.Value * Weight * RecipeGain;
	}
}

void FVIPExpressionLayer::Set(TMap<FString, float>&& InOffsets)
{
	FScopeLock Lock(&Mutex);
	Offsets = MoveTemp(InOffsets);
}

void FVIPExpressionLayer::SetRest(float InRest)
{
	FScopeLock Lock(&Mutex);
	Rest = FMath::Clamp(InRest, 0.0f, 1.0f);
}

void FVIPExpressionLayer::ApplyTo(TMap<FString, float>& AnimationData)
{
	FScopeLock Lock(&Mutex);
	if (Rest > 0)
	{
		const float Keep = 1.0f - Rest;
		for (TPair<FString, float>& Control : AnimationData)
		{
			Control.Value *= Keep;
		}
	}
	for (const TPair<FString, float>& Offset : Offsets)
	{
		if (float* Value = AnimationData.Find(Offset.Key))
		{
			*Value = FMath::Clamp(*Value + Offset.Value, 0.0f, 1.0f);
		}
	}
}
