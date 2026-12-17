import numpy as np
import pytest
import ObjectIntensityProfiling as oip


def test_blocks(tmp_path):
    lab,a=oip.demo_data()
    result=oip.profile(lab,{"A":a,"B":a*0},bins=20,spacing_um=(2,1,1))
    values=result.values(3,"A")
    assert np.isnan(values).any()
    assert np.nanmax(values)==np.nanmin(values)==150
    assert np.nanmax(result.values(3,"B"))==0
    assert result.objects.Samples.tolist()==[192]*8
    assert result.objects.Contrast.sum()==0 and result.objects.Energy.min()==1
    assert result.aggregate.Objects.max()==4
    result.to_csv(tmp_path/"profile.csv",table="objects")


def test_2d_singleton_and_box():
    lab=np.zeros((5,5),int)
    lab[2,2]=53
    result=oip.profile(lab,lab)
    assert result.values(53)[0]==53 and np.isnan(result.values(53)[1])
    assert oip.profile(lab,lab,region="box",margin=1).objects.Samples.item()==9
    assert oip.profile(lab*0,lab).objects.empty
    with pytest.raises(ValueError):
        oip.profile(lab,lab[:1])


def test_profile_reference_thresholds_and_curve_switches():
    labels=np.ones((2,2),int)
    a=np.array([[0.,1.],[2.,4.]])
    b=np.array([[2.,-1.],[0.,3.]])
    p=oip.profile(labels,{"A":a,"B":b},reference="B",reference_threshold=2,
                  partner_threshold=1,radial_profile=False,angular=False,principal=False,
                  concentric=False,curve_bins=7)
    row=p.objects.iloc[0]
    assert row.Reference=="B"
    assert row.Pearson==pytest.approx(np.corrcoef(a.ravel(),b.ravel())[0,1])
    assert row.Overlap==pytest.approx(11/np.sqrt(21*14))
    assert row.MandersM1==pytest.approx(3/5) and row.MandersM2==pytest.approx(4/7)
    assert set(p.profiles.Axis)=={"X","Y"} and len(p.profiles)==28
    assert "RingCompleteness" not in p.objects and "CoreEdge" not in p.objects
    q=oip.profile(labels,a,correlation=False)
    assert "Pearson" not in q.objects
    with pytest.raises(ValueError,match="reference"):
        oip.profile(labels,a,reference="missing")


def test_fiji_profile_normalization_and_padding():
    labels=np.ones((1,3),int)
    data=np.array([[1.,2.,3.]])
    for mode,expected in (("minmax",[0,.5,1]),("mean",[.5,1,1.5]),
                          ("zscore",[-np.sqrt(1.5),0,np.sqrt(1.5)])):
        result=oip.profile(labels,data,normalization=mode,curve_bins=3)
        rows=result.profiles.query("Axis=='X'")
        np.testing.assert_allclose(rows.Normalized,expected)
        np.testing.assert_allclose(rows.Mean,[1,2,3])
    zero=oip.profile(labels,data-2,normalization="mean")
    assert zero.aggregate.NormalizedObjects.sum()==0
    flat=oip.profile(labels,labels,normalization="zscore")
    assert (flat.profiles.Normalized.dropna()==0).all()
    assert flat.profiles.Normalized.isna().equals(flat.profiles.Samples==0)
    patch=np.pad(np.ones((2,6),int),3)
    result=oip.profile(patch,patch,region="box",padding_percent=25)
    assert result.objects.Samples.item()==40
    with pytest.raises(ValueError,match="padding"):
        oip.profile(patch,patch,region="box",margin=1,padding_percent=5)


def test_java_profiles():
    from pathlib import Path
    import pandas as pd
    original=pd.read_csv(Path(__file__).parent/"reference/profiles.csv")
    labels,_=oip.demo_data()
    z,y,x=np.indices(labels.shape)
    data=oip.profile(labels,1+x+3*y+z*z,spacing_um=(2,1,1))
    cols=["Label","Axis","Bin"]
    both=original.merge(data.profiles,on=cols,validate="one_to_one")
    assert len(both)==len(original)==140
    np.testing.assert_allclose(both.Mean_x,both.Mean_y,equal_nan=True,atol=1e-9)


def test_reference_orients_all_axes_without_correlation():
    lab=np.ones((3,5),int)
    a=np.tile(np.arange(5),(3,1))
    b=a[:,::-1]
    result=oip.profile(lab,{"A":a,"B":b},reference="B",correlation=False,curve_bins=5)
    np.testing.assert_allclose(result.values(1,"A","PC1"),np.arange(5)[::-1])
    np.testing.assert_allclose(result.values(1,"B","PC1"),np.arange(5))
    np.testing.assert_allclose(result.objects.PCMajorPolarity,[-.5,.5])
    np.testing.assert_allclose(result.values(1,"A","PC3"),[np.nan,np.nan,2,np.nan,np.nan])
    assert result.objects.Elongation.iloc[0]==pytest.approx(np.sqrt(3))
    lab=np.array([[1,1,1,0,0,0,1]])
    result=oip.profile(lab,lab,curve_bins=7)
    counts=result.profiles.query("Axis=='PC1'").Samples.to_numpy()
    np.testing.assert_array_equal(counts,[0,1,1,1,0,0,1])


def test_profile_classes_complete_curves_and_classes_by_partner():
    lab=np.repeat(np.arange(1,5),5)[None,:].repeat(3,axis=0)
    a=np.tile(np.r_[0:5,0:5,4:-1:-1,4:-1:-1],(3,1))
    b=4-a
    config=dict(curve_bins=5,profile_classes=True,profile_class_type="marginal_x",profile_classes_k=2)
    result=oip.profile(lab,{"A":a,"B":b},**config)
    assert result.objects.ProfileClass.tolist()==[1,2,1,2,2,1,2,1]
    assert result.objects.ProfileDistance.eq(0).all()
    with pytest.raises(ValueError,match="Enable"):
        oip.profile(lab,a,marginal=False,**config)
    assert oip.profile(lab,a,profile_classes=True,bins=100).objects.ProfileClass.isna().all()


def test_java_directional_texture_and_moments():
    board=np.indices((16,16)).sum(axis=0)%2
    labels=np.ones_like(board)
    result=oip.profile(labels,board,glcm=True,texture_levels=2,zernike=True,
                       zernike_degree=3,texture_classes=True)
    row=result.objects.iloc[0]
    assert row.Contrast==pytest.approx(.5)
    assert row.Homogeneity==pytest.approx(.75)
    assert row.Entropy==pytest.approx(1,abs=1e-4)
    assert row.ASM==pytest.approx(.5,abs=1e-4)
    assert row.Correlation==pytest.approx(0)
    assert row.GLCMReliable and row.Pairs==930
    assert row.FeatureReliable and row.TextureClass==1
    assert row.ZernikeReliable and row.Zernike_0_0==pytest.approx(1)
    assert row.Zernike_1_1==pytest.approx(0,abs=1e-12)
    assert oip.profile(labels,board,glcm=True,glcm_distance=2).objects.Contrast.item()==0
    small=oip.profile(labels,board,glcm=True,minimum_texture_voxels=300,zernike=True,texture_classes=True)
    assert small.objects.Suppressed.item() and small.objects.Contrast.isna().all()
    assert small.objects.TextureClass.isna().all() and small.objects.Zernike_0_0.item()==1
    flat=oip.profile(labels,labels,glcm=True,texture_classes=True,zernike=True)
    assert not flat.objects.GLCMReliable.item() and flat.objects.Correlation.isna().all()
    assert flat.objects.Gabor0.item()==flat.objects.Wavelet4.item()==0
    with pytest.raises(ValueError,match="zernike_degree"):
        oip.profile(labels,board,zernike=True,zernike_degree=21)


def test_texture_mask_is_independent_of_sampling_box():
    image=np.arange(2*20*20).reshape(2,20,20)
    lab=np.ones_like(image)
    lab[:,0]=0
    lab[0,:,10:]=0
    lab[1,:,:10]=0
    result=oip.profile(lab,image,glcm=True,zernike=True,texture_classes=True,region="box",margin=1)
    expected=oip.profile(np.ones((19,20),int),np.where(lab,image,0).max(axis=0)[1:],
                         glcm=True,zernike=True,texture_classes=True)
    for key in ("Gabor45","Wavelet1","Zernike_3_1"):
        assert result.objects[key].item()==pytest.approx(expected.objects[key].item())


def test_texture_map_and_fixed_ranges():
    from ObjectIntensityProfiling.texture import class_map
    from io import BytesIO
    import tifffile
    image=np.indices((16,16)).sum(axis=0)%2
    labels=np.full_like(image,77)
    result=oip.profile(labels,image,glcm=True,texture_levels=2,texture_classes=True,
                       quantization_ranges={"Signal":[0,10]})
    assert result.objects.Contrast.item()==0
    labels[0]=0
    with tifffile.TiffFile(BytesIO(class_map(labels,result.objects))) as tif:
        np.testing.assert_equal(tif.asarray(),(labels>0).astype("uint8"))
        assert tif.pages[0].colormap[:,1].any() and not tif.pages[0].colormap[:,0].any()
    with pytest.raises(ValueError,match="quantization"):
        oip.profile(labels,image,glcm=True,quantization_ranges={"Signal":[10,0]})


def test_texture_only():
    lab,a=oip.demo_data()
    result=oip.profile(lab,a,radial_profile=False,angular=False,principal=False,marginal=False,
                       concentric=False,correlation=False,glcm=True)
    assert result.aggregate.empty and result.profiles.empty
    assert result.objects.Contrast.eq(0).all() and "Energy" not in result.objects


def test_java_object_order_and_flat_reference_direction():
    z,y,x=np.indices((5,54,78))
    labels=np.zeros_like(x)
    labels[(abs(x-y-26)<=4)&(y>=22)&(y<=38)]=2
    labels[:,1:3,1:3]=9
    signal=8+x*2+y+z*z+((x%7)*y)%13
    result=oip.profile(labels,{"Signal":signal,"Marker":np.full_like(signal,17)},
                       reference="Marker",spacing_um=(1.25,.39,.26),curve_bins=11,glcm=False)
    assert result.objects.Label.tolist()==[9,9,2,2]
    major=result.values(2,"Signal","PC1")
    np.testing.assert_allclose(major[[0,-1]],[190.88888888888889,133.44444444444446])
