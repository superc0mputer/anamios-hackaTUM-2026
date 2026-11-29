#include "VIPSigns.h"

#include "Components/DecalComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "GameFramework/Actor.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"

DEFINE_LOG_CATEGORY_STATIC(LogVIPSigns, Log, All);

namespace
{
	const FName SkinHue = TEXT("Basecolor Global Hue Post-Bake");
	const FName SkinValue = TEXT("Basecolor Global Value Post-Bake");
	const FName SkinSaturation = TEXT("Basecolor Global Saturation Post-Bake");
	const FName SkinTint = TEXT("Basecolor Global Multiply Post-Bake");
	const FName SkinRoughness = TEXT("Roughness Global Multiply Post-Bake");
	const FName SkinSpecular = TEXT("Specular Global Multiply Post-Bake");
	const FName SkinRoughnessOffset = TEXT("Roughness Global Offset Post-Bake");
	const FName ScleraTint = TEXT("Sclera Color Multiply");
	const FName ScleraVeins = TEXT("Sclera Irritation Veins Opacity");
	const FName LacrimalOpacity = TEXT("Opacity");          // the wet line along the lower lid
	const FName DecalStrength = TEXT("Strength");
	const TCHAR* SweatDecalPath = TEXT("/Game/Patient/Materials/M_SweatDecal.M_SweatDecal");
	const TCHAR* TearDecalPath = TEXT("/Game/Patient/Materials/M_TearDecal.M_TearDecal");
	const TCHAR* TearMaskPath = TEXT("/Game/Patient/Textures/T_TearMask.T_TearMask");
	const TCHAR* SweatMaskPath = TEXT("/Game/Patient/Textures/T_SweatMask.T_SweatMask");
	// Decals lay a texture's rows across the face: images drawn upright (tear track, sweat beads) need a
	// quarter turn, and the decal's Y size is then their height. Without it the beads were stretched into
	// streaks and the tear track lay sideways.
	const float TearRoll = 90.0f;

	/** Testing: -VIPSweatMat= / -VIPTearMat= swap the decal material, -VIPSweatBeads= / -VIPTearTrack= set its strength. */
	FString TestOption(const TCHAR* Flag, const TCHAR* Default)
	{
		FString Value = Default;
		FParse::Value(FCommandLine::Get(), Flag, Value);
		return Value;
	}
	float TestNumber(const TCHAR* Flag, float Default)
	{
		float Value = Default;
		FParse::Value(FCommandLine::Get(), Flag, Value);
		return Value;
	}

	const FName ScleraArea = TEXT("Sclera Irritation Area Size");
	const TCHAR* TintDecalPath = TEXT("/Game/Patient/Materials/M_TintDecal.M_TintDecal");
	const TCHAR* SoftSpotPath = TEXT("/Game/Patient/Textures/T_SoftSpot.T_SoftSpot");
	const TCHAR* EyeRingPath = TEXT("/Game/Patient/Textures/T_EyeRing.T_EyeRing");

	/**
	 * What all signs together do, on top of the original values. Tuned with -VIPShots side by side
	 * at the demo camera distance (2026-11-28): the face is about 360 px wide there, so the sclera is
	 * only a few pixels and eye signs need the skin round the eyes (tint decals below) to be seen.
	 */
	struct FLook
	{
		float SaturationAdd = 0; // "Saturation Post-Bake" is an offset (0 = unchanged; -1 grey, +0.5 already red)
		float Value = 1;
		FLinearColor Tint = FLinearColor::White;
		float Roughness = 1;
		float RoughnessAdd = 0;  // "Roughness Global Offset Post-Bake" (0 = unchanged)
		float Specular = 1;
		FLinearColor Sclera = FLinearColor::White;
		float Veins = 0;         // added, 0 to 1
		float VeinArea = 1;      // multiplier on how much of the sclera the veins cover
		float Lacrimal = 0;      // 0 = the original tear film, 1 = a clearly wet lower lid
		// tint decals, 0 to 1
		float EyeRims = 0;       // red lid margins
		float UnderEyes = 0;     // dark circles
		float Nose = 0;          // red nose tip
		float Cheeks = 0;        // red cheeks
		float Lips = 0;          // bluish lips
		float SweatDecal = 0;
		float TearDecal = 0;
		float TearStreak = 0;    // darker wet track down the cheek (tint decal)
	};

	void Add(FLook& Look, const FString& Sign, float S)
	{
		auto Mix = [S](const FLinearColor& Full) { return FMath::Lerp(FLinearColor::White, Full, S); };
		if (Sign == TEXT("pale"))
		{
			// stronger turned darker skin chalk white (checked on Walter, Trey and Sunita)
			Look.SaturationAdd -= 0.16f * S;
			Look.Value *= FMath::Lerp(1.0f, 1.06f, S);
			Look.Tint *= Mix(FLinearColor(0.97f, 0.99f, 1.02f));
		}
		else if (Sign == TEXT("jaundice"))
		{
			Look.Tint *= Mix(FLinearColor(0.97f, 1.0f, 0.68f)); // less red than the skin: yellow, not orange or mustard
			Look.Sclera *= Mix(FLinearColor(1.0f, 0.8f, 0.2f));
		}
		else if (Sign == TEXT("cyanosis"))
		{
			Look.Tint *= Mix(FLinearColor(0.8f, 0.87f, 1.06f));
			Look.SaturationAdd -= 0.1f * S;
			Look.Lips += 0.95f * S;
		}
		else if (Sign == TEXT("flushed"))
		{
			Look.Tint *= Mix(FLinearColor(1.06f, 0.9f, 0.9f));
			Look.SaturationAdd += 0.06f * S;
			Look.Cheeks += 0.9f * S;
			Look.Nose += 0.35f * S;
		}
		else if (Sign == TEXT("sweaty"))
		{
			// a sheen, not a mirror: at 0.3 roughness and 2.2x specular the face looked oiled, and
			// 0.42 / -0.3 / 1.75x still glowed in the demo; the skin's own sheen carries sweat
			// (decals cannot add shine without white marks)
			Look.Roughness *= FMath::Lerp(1.0f, 0.62f, S);
			Look.RoughnessAdd -= 0.15f * S;
			Look.Specular *= FMath::Lerp(1.0f, 1.3f, S);
			Look.SweatDecal += TestNumber(TEXT("VIPSweatBeads="), 0.9f) * S; // bead shapes (no white since the decal stopped writing roughness)
		}
		else if (Sign == TEXT("red_eyes"))
		{
			Look.Veins += 1.0f * S;
			Look.VeinArea *= FMath::Lerp(1.0f, 3.0f, S);
			Look.Sclera *= Mix(FLinearColor(1.0f, 0.6f, 0.55f));
			Look.EyeRims += 0.9f * S;
		}
		else if (Sign == TEXT("tears"))
		{
			Look.Veins += 0.5f * S;
			Look.VeinArea *= FMath::Lerp(1.0f, 2.0f, S);
			Look.Sclera *= Mix(FLinearColor(1.0f, 0.82f, 0.8f));
			Look.Lacrimal += S;
			Look.EyeRims += 0.6f * S;
			Look.Nose += 0.7f * S;
			Look.Cheeks += 0.2f * S;
			Look.TearStreak += S;
			Look.TearDecal += TestNumber(TEXT("VIPTearTrack="), 1.0f) * S; // wet track shape, with the darker streak
		}
		else if (Sign == TEXT("tired"))
		{
			Look.Veins += 0.5f * S;
			Look.Sclera *= Mix(FLinearColor(1.0f, 0.9f, 0.88f));
			Look.SaturationAdd -= 0.08f * S;
			Look.Value *= FMath::Lerp(1.0f, 0.96f, S);
			Look.UnderEyes += 1.0f * S;
			Look.EyeRims += 0.25f * S;
		}
	}

	bool HasScalar(UMaterialInterface* Material, const FName& Name, float& Out)
	{
		return Material && Material->GetScalarParameterValue(FHashedMaterialParameterInfo(Name), Out);
	}

	bool HasVector(UMaterialInterface* Material, const FName& Name, FLinearColor& Out)
	{
		return Material && Material->GetVectorParameterValue(FHashedMaterialParameterInfo(Name), Out);
	}
}

namespace
{
	/** A decal on the face, created on first use and kept on the head bone so it moves with the head. */
	UDecalComponent* FaceDecal(AActor& Patient, USkeletalMeshComponent& Face, const FName& Tag, const TCHAR* MaterialPath,
		const FVector& Offset, const FVector& Extent, float Roll, const TCHAR* MaskPath = nullptr, const FLinearColor* Color = nullptr)
	{
		TInlineComponentArray<UDecalComponent*> Existing(&Patient);
		for (UDecalComponent* Decal : Existing)
		{
			if (Decal->ComponentHasTag(Tag))
			{
				return Decal;
			}
		}
		UMaterialInterface* Material = LoadObject<UMaterialInterface>(nullptr, MaterialPath);
		if (!Material)
		{
			static TSet<FString> Warned;
			if (!Warned.Contains(MaterialPath))
			{
				Warned.Add(MaterialPath);
				UE_LOG(LogVIPSigns, Warning, TEXT("%s not found (rebuild the room with build.sh): no decal"), MaterialPath);
			}
			return nullptr;
		}

		// Where the face is: between the eyes, facing away from the head's centre
		const FName LeftEye = TEXT("FACIAL_L_Eye");
		const FName RightEye = TEXT("FACIAL_R_Eye");
		const FName Head = Face.DoesSocketExist(TEXT("head")) ? FName(TEXT("head")) : NAME_None;
		if (!Face.DoesSocketExist(LeftEye) || !Face.DoesSocketExist(RightEye))
		{
			UE_LOG(LogVIPSigns, Warning, TEXT("Face has no eye bones: no decal"));
			return nullptr;
		}
		const FVector L = Face.GetSocketLocation(LeftEye);
		const FVector R = Face.GetSocketLocation(RightEye);
		const FVector Centre = (L + R) * 0.5f;
		const FVector Side = (L - R).GetSafeNormal(); // towards the patient's left
		// Offsets and sizes are for eyes 6.2 cm apart; smaller and larger faces scale with them
		const float Scale = FMath::Clamp(FVector::Distance(L, R) / 6.2f, 0.75f, 1.3f);
		FVector Forward = FVector::CrossProduct(Side, FVector::UpVector).GetSafeNormal();
		const FVector HeadCentre = Head.IsNone() ? Face.GetComponentLocation() : Face.GetSocketLocation(Head);
		if (FVector::DotProduct(Forward, Centre - HeadCentre) < 0)
		{
			Forward = -Forward;
		}
		const FVector Up = FVector::VectorPlaneProject(FVector::UpVector, Forward).GetSafeNormal();

		UDecalComponent* Decal = NewObject<UDecalComponent>(&Patient);
		Decal->ComponentTags.Add(Tag);
		Decal->DecalSize = FVector(Extent.X, Extent.Y * Scale, Extent.Z * Scale);
		Decal->SortOrder = MaskPath ? 5 : 10; // colour under the wet highlights
		Decal->SetFadeScreenSize(0.0f);
		UMaterialInstanceDynamic* Dynamic = UMaterialInstanceDynamic::Create(Material, Decal);
		if (MaskPath)
		{
			if (UTexture* Mask = LoadObject<UTexture>(nullptr, MaskPath))
			{
				Dynamic->SetTextureParameterValue(TEXT("Mask"), Mask);
			}
		}
		if (Color)
		{
			Dynamic->SetVectorParameterValue(TEXT("Color"), *Color);
		}
		Decal->SetDecalMaterial(Dynamic);
		Decal->RegisterComponent();
		// Offset: X towards the patient's left, Y forward, Z up (cm from between the eyes). The decal
		// projects along its X axis, so it points into the face
		const FVector Where = Centre + (Side * Offset.X + Up * Offset.Z) * Scale + Forward * Offset.Y;
		const FRotator Into = FRotationMatrix::MakeFromXZ(-Forward, Up).Rotator();
		Decal->SetWorldLocationAndRotation(Where, FRotator(FQuat(Into) * FQuat(FVector::ForwardVector, FMath::DegreesToRadians(Roll))));
		Decal->AttachToComponent(&Face, FAttachmentTransformRules::KeepWorldTransform, Head);
		Face.SetReceivesDecals(true);
		UE_LOG(LogVIPSigns, Display, TEXT("Decal %s at %s on %s"), *Tag.ToString(), *Where.ToCompactString(), *Patient.GetName());
		return Decal;
	}

	void SetDecal(UDecalComponent* Decal, float Strength)
	{
		if (!Decal)
		{
			return;
		}
		if (UMaterialInstanceDynamic* Dynamic = Cast<UMaterialInstanceDynamic>(Decal->GetDecalMaterial()))
		{
			Dynamic->SetScalarParameterValue(DecalStrength, Strength);
		}
		Decal->SetVisibility(Strength > 0.01f);
	}

	/** A soft colour patch on the face: blends the skin towards Color, at most Max (at sign strength 1). */
	struct FTintSpot
	{
		const TCHAR* Tag;
		FVector Offset;   // X towards the patient's left, Y forward, Z up (cm from between the eyes)
		FVector Extent;   // projection depth, half width, half height
		bool bRing;       // T_EyeRing instead of T_SoftSpot
		FLinearColor Color; // linear base colour (skin is about 0.4, 0.2, 0.15)
		float Max;
		float FLook::* Amount;
		float Roll = 0;
		const TCHAR* Mask = nullptr; // instead of the ring or spot
	};

	const FLinearColor LidRed(0.4f, 0.07f, 0.06f); // brighter glowed pink on darker skin
	const FLinearColor Bruise(0.09f, 0.05f, 0.07f);
	const FLinearColor Blush(0.58f, 0.13f, 0.11f);
	const FLinearColor Dusky(0.12f, 0.11f, 0.24f);
	const FTintSpot TintSpots[] = {
		{TEXT("VIPRimL"), FVector(3.1f, 6, 0.1f), FVector(8, 1.9f, 1.5f), true, LidRed, 0.5f, &FLook::EyeRims},
		{TEXT("VIPRimR"), FVector(-3.1f, 6, 0.1f), FVector(8, 1.9f, 1.5f), true, LidRed, 0.5f, &FLook::EyeRims},
		{TEXT("VIPUnderL"), FVector(3.0f, 6, -1.8f), FVector(8, 2.1f, 1.1f), false, Bruise, 0.6f, &FLook::UnderEyes},
		{TEXT("VIPUnderR"), FVector(-3.0f, 6, -1.8f), FVector(8, 2.1f, 1.1f), false, Bruise, 0.6f, &FLook::UnderEyes},
		{TEXT("VIPNose"), FVector(0, 8, -4.0f), FVector(9, 1.5f, 1.4f), false, Blush, 0.5f, &FLook::Nose},
		{TEXT("VIPCheekL"), FVector(4.1f, 6, -3.7f), FVector(8, 2.6f, 2.1f), false, Blush, 0.6f, &FLook::Cheeks},
		{TEXT("VIPCheekR"), FVector(-4.1f, 6, -3.7f), FVector(8, 2.6f, 2.1f), false, Blush, 0.6f, &FLook::Cheeks},
		// upright textures: quarter turn, Y is the height (see TearRoll)
		{TEXT("VIPStreakL"), FVector(2.5f, 6, -3.0f), FVector(8, 3.3f, 1.15f), false, FLinearColor(0.03f, 0.02f, 0.02f), 0.17f, &FLook::TearStreak, TearRoll - 3, TearMaskPath},
		{TEXT("VIPStreakR"), FVector(-2.5f, 6, -3.0f), FVector(8, 3.3f, 1.15f), false, FLinearColor(0.03f, 0.02f, 0.02f), 0.17f, &FLook::TearStreak, TearRoll + 3, TearMaskPath},
		// faint glints on the sweat beads (the bead shapes alone hardly show in the room's soft light)
		{TEXT("VIPGlintForehead"), FVector(0, 6, 5.5f), FVector(8, 3.2f, 7.5f), false, FLinearColor(0.78f, 0.72f, 0.66f), 0.04f, &FLook::SweatDecal, TearRoll, SweatMaskPath},
		{TEXT("VIPLips"), FVector(0, 7, -7.5f), FVector(8, 2.3f, 1.0f), false, Dusky, 0.55f, &FLook::Lips},
	};

	void ApplyDecals(AActor& Patient, const FLook& Look)
	{
		TInlineComponentArray<USkeletalMeshComponent*> Meshes(&Patient);
		USkeletalMeshComponent* const* Face = Meshes.FindByPredicate([](const USkeletalMeshComponent* Mesh) { return Mesh->GetName() == TEXT("Face"); });
		if (!Face)
		{
			return;
		}
		// Decals are made on first use and then kept (hidden at 0), so removing a sign works
		const bool bAny = Patient.FindComponentByClass<UDecalComponent>() != nullptr;
		const float Sweat = FMath::Clamp(Look.SweatDecal, 0.0f, 1.0f);
		const float Tears = FMath::Clamp(Look.TearDecal, 0.0f, 1.0f);
		static const FString SweatMat = TestOption(TEXT("VIPSweatMat="), SweatDecalPath);
		static const FString TearMat = TestOption(TEXT("VIPTearMat="), TearDecalPath);
		// Sweat: forehead and temples, upper lip. Tears: a track below each eye, slightly outwards
		if (Sweat > 0.01f || bAny)
		{
			SetDecal(FaceDecal(Patient, **Face, TEXT("VIPSweatForehead"), *SweatMat, FVector(0, 6, 5.5f), FVector(8, 3.2f, 7.5f), TearRoll), Sweat);
			SetDecal(FaceDecal(Patient, **Face, TEXT("VIPSweatLip"), *SweatMat, FVector(0, 6, -6.4f), FVector(8, 0.7f, 2.4f), TearRoll), Sweat * 0.6f); // above the lip, not on it
		}
		if (Tears > 0.01f || bAny)
		{
			SetDecal(FaceDecal(Patient, **Face, TEXT("VIPTearL"), *TearMat, FVector(2.5f, 6, -3.0f), FVector(8, 3.3f, 1.15f), TearRoll - 3), Tears);
			SetDecal(FaceDecal(Patient, **Face, TEXT("VIPTearR"), *TearMat, FVector(-2.5f, 6, -3.0f), FVector(8, 3.3f, 1.15f), TearRoll + 3), Tears);
		}
		for (const FTintSpot& Spot : TintSpots)
		{
			const float Amount = FMath::Clamp(Look.*Spot.Amount, 0.0f, 1.0f);
			if (Amount > 0.01f || bAny)
			{
				SetDecal(FaceDecal(Patient, **Face, Spot.Tag, TintDecalPath, Spot.Offset, Spot.Extent, Spot.Roll,
					Spot.Mask ? Spot.Mask : Spot.bRing ? EyeRingPath : SoftSpotPath, &Spot.Color), Amount * Spot.Max);
			}
		}
	}
}

bool VIPSigns::IsKnown(const FString& Sign)
{
	return Names().Contains(Sign.ToLower());
}

const TArray<FString>& VIPSigns::Names()
{
	static const TArray<FString> All = {TEXT("sweaty"), TEXT("pale"), TEXT("flushed"), TEXT("tears"), TEXT("red_eyes"),
		TEXT("tired"), TEXT("jaundice"), TEXT("cyanosis")};
	return All;
}

void VIPSigns::Apply(AActor& Patient, const TArray<FString>& Signs, float Strength)
{
	TMap<FString, float> Strengths;
	for (const FString& Sign : Signs)
	{
		Strengths.Add(Sign.TrimStartAndEnd().ToLower(), Strength);
	}
	Apply(Patient, Strengths);
}

void VIPSigns::Apply(AActor& Patient, const TMap<FString, float>& Strengths)
{
	FLook Look;
	for (const TPair<FString, float>& Sign : Strengths)
	{
		const FString Name = Sign.Key.TrimStartAndEnd().ToLower();
		if (!IsKnown(Name))
		{
			UE_LOG(LogVIPSigns, Warning, TEXT("Unknown visible sign '%s', ignored"), *Sign.Key);
			continue;
		}
		if (Sign.Value > 0.001f)
		{
			Add(Look, Name, FMath::Clamp(Sign.Value, 0.0f, 1.5f));
		}
	}

	int32 Changed = 0;
	TInlineComponentArray<USkeletalMeshComponent*> Meshes(&Patient);
	for (USkeletalMeshComponent* Mesh : Meshes)
	{
		for (int32 Slot = 0; Slot < Mesh->GetNumMaterials(); ++Slot)
		{
			UMaterialInterface* Current = Mesh->GetMaterial(Slot);
			UMaterialInstanceDynamic* Dynamic = Cast<UMaterialInstanceDynamic>(Current);
			UMaterialInterface* Original = Dynamic ? Dynamic->Parent.Get() : Current;
			float Scalar = 0;
			FLinearColor Color;
			const bool bSkin = HasScalar(Original, SkinSaturation, Scalar);
			const bool bEye = HasVector(Original, ScleraTint, Color);
			const bool bLacrimal = Original && Original->GetName().Contains(TEXT("LacrimalFluid")) && HasScalar(Original, LacrimalOpacity, Scalar);
			if (!bSkin && !bEye && !bLacrimal)
			{
				continue;
			}
			if (!Dynamic)
			{
				Dynamic = Mesh->CreateAndSetMaterialInstanceDynamic(Slot);
			}
			if (!Dynamic)
			{
				continue;
			}
			if (bSkin)
			{
				if (HasScalar(Original, SkinSaturation, Scalar)) { Dynamic->SetScalarParameterValue(SkinSaturation, Scalar + Look.SaturationAdd); }
				if (HasScalar(Original, SkinValue, Scalar))      { Dynamic->SetScalarParameterValue(SkinValue, Scalar * Look.Value); }
				if (HasScalar(Original, SkinRoughness, Scalar))  { Dynamic->SetScalarParameterValue(SkinRoughness, Scalar * Look.Roughness); }
				if (HasScalar(Original, SkinRoughnessOffset, Scalar)) { Dynamic->SetScalarParameterValue(SkinRoughnessOffset, Scalar + Look.RoughnessAdd); }
				if (HasScalar(Original, SkinSpecular, Scalar))   { Dynamic->SetScalarParameterValue(SkinSpecular, Scalar * Look.Specular); }
				if (HasVector(Original, SkinTint, Color))        { Dynamic->SetVectorParameterValue(SkinTint, Color * Look.Tint); }
			}
			if (bEye)
			{
				Dynamic->SetVectorParameterValue(ScleraTint, Color * Look.Sclera);
				if (HasScalar(Original, ScleraVeins, Scalar))
				{
					Dynamic->SetScalarParameterValue(ScleraVeins, FMath::Clamp(Scalar + Look.Veins, 0.0f, 1.0f));
				}
				if (HasScalar(Original, ScleraArea, Scalar))
				{
					Dynamic->SetScalarParameterValue(ScleraArea, FMath::Clamp(Scalar * Look.VeinArea, 0.0f, 0.8f));
				}
			}
			if (bLacrimal && HasScalar(Original, LacrimalOpacity, Scalar))
			{
				// the original film is nearly invisible (0.015); tears make the lower lid visibly wet
				Dynamic->SetScalarParameterValue(LacrimalOpacity, FMath::Lerp(Scalar, 0.5f, FMath::Clamp(Look.Lacrimal, 0.0f, 1.0f)));
			}
			++Changed;
		}
	}
	ApplyDecals(Patient, Look);
	UE_LOG(LogVIPSigns, Verbose, TEXT("Visible signs on %d materials of %s"), Changed, *Patient.GetName());
}

int32 VIPSigns::SetParameter(AActor& Patient, const FString& Spec)
{
	FString Name, Value;
	if (!Spec.Split(TEXT("@"), &Name, &Value, ESearchCase::IgnoreCase, ESearchDir::FromEnd))
	{
		return 0;
	}
	TArray<FString> Parts;
	Value.ParseIntoArray(Parts, TEXT(":"));
	const FName Param(*Name.TrimStartAndEnd());
	int32 Changed = 0;
	TInlineComponentArray<USkeletalMeshComponent*> Meshes(&Patient);
	for (USkeletalMeshComponent* Mesh : Meshes)
	{
		for (int32 Slot = 0; Slot < Mesh->GetNumMaterials(); ++Slot)
		{
			UMaterialInterface* Current = Mesh->GetMaterial(Slot);
			float Scalar = 0;
			FLinearColor Color;
			const bool bScalar = Parts.Num() == 1 && HasScalar(Current, Param, Scalar);
			const bool bVector = Parts.Num() >= 3 && HasVector(Current, Param, Color);
			if (!bScalar && !bVector)
			{
				continue;
			}
			UMaterialInstanceDynamic* Dynamic = Cast<UMaterialInstanceDynamic>(Current);
			if (!Dynamic)
			{
				Dynamic = Mesh->CreateAndSetMaterialInstanceDynamic(Slot);
			}
			if (!Dynamic)
			{
				continue;
			}
			if (bScalar)
			{
				Dynamic->SetScalarParameterValue(Param, FCString::Atof(*Parts[0]));
			}
			else
			{
				Dynamic->SetVectorParameterValue(Param, FLinearColor(FCString::Atof(*Parts[0]), FCString::Atof(*Parts[1]), FCString::Atof(*Parts[2]),
					Parts.Num() > 3 ? FCString::Atof(*Parts[3]) : Color.A));
			}
			UE_LOG(LogVIPSigns, Display, TEXT("Set %s = %s on %s slot %d (was %s)"), *Param.ToString(), *Value, *Mesh->GetName(), Slot,
				bScalar ? *FString::SanitizeFloat(Scalar) : *Color.ToString());
			++Changed;
		}
	}
	return Changed;
}

void VIPSigns::DumpParameters(AActor& Patient)
{
	TInlineComponentArray<USkeletalMeshComponent*> Meshes(&Patient);
	for (USkeletalMeshComponent* Mesh : Meshes)
	{
		for (int32 Slot = 0; Slot < Mesh->GetNumMaterials(); ++Slot)
		{
			UMaterialInterface* Material = Mesh->GetMaterial(Slot);
			if (!Material)
			{
				continue;
			}
			TArray<FMaterialParameterInfo> Infos;
			TArray<FGuid> Ids;
			Material->GetAllScalarParameterInfo(Infos, Ids);
			for (const FMaterialParameterInfo& Info : Infos)
			{
				float Value = 0;
				Material->GetScalarParameterValue(FHashedMaterialParameterInfo(Info), Value);
				UE_LOG(LogVIPSigns, Display, TEXT("PARAM %s[%d] %s scalar %s = %g"), *Mesh->GetName(), Slot, *Material->GetName(), *Info.Name.ToString(), Value);
			}
			Infos.Reset();
			Ids.Reset();
			Material->GetAllVectorParameterInfo(Infos, Ids);
			for (const FMaterialParameterInfo& Info : Infos)
			{
				FLinearColor Value;
				Material->GetVectorParameterValue(FHashedMaterialParameterInfo(Info), Value);
				UE_LOG(LogVIPSigns, Display, TEXT("PARAM %s[%d] %s vector %s = %s"), *Mesh->GetName(), Slot, *Material->GetName(), *Info.Name.ToString(), *Value.ToString());
			}
		}
	}
}
