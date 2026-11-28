#include "VIPSigns.h"

#include "Components/DecalComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "GameFramework/Actor.h"
#include "Materials/MaterialInstanceDynamic.h"

DEFINE_LOG_CATEGORY_STATIC(LogVIPSigns, Log, All);

namespace
{
	const FName SkinHue = TEXT("Basecolor Global Hue Post-Bake");
	const FName SkinValue = TEXT("Basecolor Global Value Post-Bake");
	const FName SkinSaturation = TEXT("Basecolor Global Saturation Post-Bake");
	const FName SkinTint = TEXT("Basecolor Global Multiply Post-Bake");
	const FName SkinRoughness = TEXT("Roughness Global Multiply Post-Bake");
	const FName SkinSpecular = TEXT("Specular Global Multiply Post-Bake");
	const FName ScleraTint = TEXT("Sclera Color Multiply");
	const FName ScleraVeins = TEXT("Sclera Irritation Veins Opacity");
	const FName LacrimalOpacity = TEXT("Opacity");          // the wet line along the lower lid
	const FName DecalStrength = TEXT("Strength");
	const TCHAR* SweatDecalPath = TEXT("/Game/Patient/Materials/M_SweatDecal.M_SweatDecal");
	const TCHAR* TearDecalPath = TEXT("/Game/Patient/Materials/M_TearDecal.M_TearDecal");

	/** What all signs together do, as multipliers and additions on the original values. */
	struct FLook
	{
		float Saturation = 1;
		float Value = 1;
		FLinearColor Tint = FLinearColor::White;
		float Roughness = 1;
		float Specular = 1;
		FLinearColor Sclera = FLinearColor::White;
		float Veins = 0; // added, 0 to 1
		float Lacrimal = 1;
	};

	void Add(FLook& Look, const FString& Sign, float S)
	{
		auto Mix = [S](const FLinearColor& Full) { return FMath::Lerp(FLinearColor::White, Full, S); };
		if (Sign == TEXT("pale"))
		{
			Look.Saturation *= FMath::Lerp(1.0f, 0.55f, S);
			Look.Value *= FMath::Lerp(1.0f, 1.08f, S);
		}
		else if (Sign == TEXT("jaundice"))
		{
			Look.Tint *= Mix(FLinearColor(1.02f, 0.98f, 0.74f));
			Look.Sclera *= Mix(FLinearColor(1.0f, 0.82f, 0.25f)); // the sclera is small on screen: strong
		}
		else if (Sign == TEXT("cyanosis"))
		{
			Look.Tint *= Mix(FLinearColor(0.82f, 0.88f, 1.06f));
			Look.Saturation *= FMath::Lerp(1.0f, 0.7f, S);
		}
		else if (Sign == TEXT("flushed"))
		{
			Look.Tint *= Mix(FLinearColor(1.1f, 0.88f, 0.86f));
			Look.Saturation *= FMath::Lerp(1.0f, 1.15f, S);
		}
		else if (Sign == TEXT("sweaty"))
		{
			Look.Roughness *= FMath::Lerp(1.0f, 0.3f, S);
			Look.Specular *= FMath::Lerp(1.0f, 2.2f, S);
		}
		else if (Sign == TEXT("red_eyes"))
		{
			Look.Veins += 1.0f * S;
			Look.Sclera *= Mix(FLinearColor(1.0f, 0.68f, 0.64f));
		}
		else if (Sign == TEXT("tears"))
		{
			Look.Veins += 0.45f * S;
			Look.Sclera *= Mix(FLinearColor(1.0f, 0.84f, 0.82f));
			Look.Lacrimal *= FMath::Lerp(1.0f, 2.5f, S);
			Look.Roughness *= FMath::Lerp(1.0f, 0.85f, S);
		}
		else if (Sign == TEXT("tired"))
		{
			Look.Veins += 0.6f * S;
			Look.Sclera *= Mix(FLinearColor(1.0f, 0.88f, 0.86f));
			Look.Saturation *= FMath::Lerp(1.0f, 0.85f, S);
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
		const FVector& Offset, const FVector& Extent, float Roll)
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
		FVector Forward = FVector::CrossProduct(Side, FVector::UpVector).GetSafeNormal();
		const FVector HeadCentre = Head.IsNone() ? Face.GetComponentLocation() : Face.GetSocketLocation(Head);
		if (FVector::DotProduct(Forward, Centre - HeadCentre) < 0)
		{
			Forward = -Forward;
		}
		const FVector Up = FVector::VectorPlaneProject(FVector::UpVector, Forward).GetSafeNormal();

		UDecalComponent* Decal = NewObject<UDecalComponent>(&Patient);
		Decal->ComponentTags.Add(Tag);
		Decal->DecalSize = Extent;
		Decal->SortOrder = 10;
		Decal->SetFadeScreenSize(0.0f);
		Decal->SetDecalMaterial(UMaterialInstanceDynamic::Create(Material, Decal));
		Decal->RegisterComponent();
		// Offset: X towards the patient's left, Y forward, Z up (cm from between the eyes). The decal
		// projects along its X axis, so it points into the face
		const FVector Where = Centre + Side * Offset.X + Forward * Offset.Y + Up * Offset.Z;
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

	void ApplyDecals(AActor& Patient, float Sweat, float Tears)
	{
		TInlineComponentArray<USkeletalMeshComponent*> Meshes(&Patient);
		USkeletalMeshComponent* const* Face = Meshes.FindByPredicate([](const USkeletalMeshComponent* Mesh) { return Mesh->GetName() == TEXT("Face"); });
		if (!Face)
		{
			return;
		}
		// Sweat: forehead and temples, upper lip. Tears: a track below each eye, slightly outwards
		if (Sweat > 0.01f || Patient.FindComponentByClass<UDecalComponent>())
		{
			SetDecal(FaceDecal(Patient, **Face, TEXT("VIPSweatForehead"), SweatDecalPath, FVector(0, 6, 5.5f), FVector(8, 7.5f, 3.2f), 0), Sweat);
			SetDecal(FaceDecal(Patient, **Face, TEXT("VIPSweatLip"), SweatDecalPath, FVector(0, 6, -6.8f), FVector(8, 2.6f, 1.0f), 0), Sweat * 0.8f);
		}
		if (Tears > 0.01f || Patient.FindComponentByClass<UDecalComponent>())
		{
			SetDecal(FaceDecal(Patient, **Face, TEXT("VIPTearL"), TearDecalPath, FVector(2.6f, 6, -3.2f), FVector(8, 0.9f, 2.6f), -8), Tears);
			SetDecal(FaceDecal(Patient, **Face, TEXT("VIPTearR"), TearDecalPath, FVector(-2.6f, 6, -3.2f), FVector(8, 0.9f, 2.6f), 8), Tears);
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
				if (HasScalar(Original, SkinSaturation, Scalar)) { Dynamic->SetScalarParameterValue(SkinSaturation, Scalar * Look.Saturation); }
				if (HasScalar(Original, SkinValue, Scalar))      { Dynamic->SetScalarParameterValue(SkinValue, Scalar * Look.Value); }
				if (HasScalar(Original, SkinRoughness, Scalar))  { Dynamic->SetScalarParameterValue(SkinRoughness, Scalar * Look.Roughness); }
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
			}
			if (bLacrimal && HasScalar(Original, LacrimalOpacity, Scalar))
			{
				Dynamic->SetScalarParameterValue(LacrimalOpacity, FMath::Clamp(Scalar * Look.Lacrimal, 0.0f, 1.0f));
			}
			++Changed;
		}
	}
	const float* Sweat = Strengths.Find(TEXT("sweaty"));
	const float* Tears = Strengths.Find(TEXT("tears"));
	ApplyDecals(Patient, Sweat ? *Sweat : 0.0f, Tears ? *Tears : 0.0f);
	UE_LOG(LogVIPSigns, Verbose, TEXT("Visible signs on %d materials of %s"), Changed, *Patient.GetName());
}
