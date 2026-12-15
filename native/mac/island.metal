#include <metal_stdlib>
using namespace metal;
struct Vertex { packed_float3 p, n; packed_float2 uv; packed_float3 color; };
struct Camera { float4 eye, right, up, forward; };
struct Out { float4 clip [[position]]; float2 uv; float3 normal, color, light; };
constant float3 sun = float3(-0.354585,0.743145,0.567454);
float3 projectSun(float3 pos) {
    float3 right = float3(0.848048, 0., 0.529919);
    return float3(dot(pos,right), dot(pos,cross(sun,right)), -dot(pos,sun)) * float3(1./78,1./78,1./256) + float3(0,0,0.5);
}
constexpr sampler pixel(coord::normalized, address::clamp_to_edge, filter::nearest);
vertex Out shadowVert(uint id [[vertex_id]], device const Vertex* v [[buffer(0)]]) {
    Out o = {}; o.clip = float4(projectSun(v[id].p),1); o.uv = v[id].uv; return o;
}
fragment void shadowCut(Out v [[stage_in]], texture2d<float> atlas [[texture(0)]]) {
    if (atlas.sample(pixel,v.uv).a < 24./255.) discard_fragment();
}
vertex Out worldVert(uint id [[vertex_id]], device const Vertex* v [[buffer(0)]], constant Camera& c [[buffer(1)]]) {
    float3 pt = v[id].p;
    float3 rel = pt - c.eye.xyz;
    float z = dot(c.forward.xyz,rel);
    Out o;
    o.clip = float4(dot(c.right.xyz,rel),dot(c.up.xyz,rel),z-0.035,z);
    o.uv = v[id].uv; o.normal = v[id].n; o.color = v[id].color;
    o.light = projectSun(pt)*float3(.5,-.5,1)+float3(.5,.5,0);
    return o;
}
float4 shadeWorld(Out v, texture2d<float> atlas, depth2d<float> depth, bool glass) {
    float4 tex = atlas.sample(pixel,v.uv);
    float2 delta = fwidth(v.uv)*float2(atlas.get_width(),atlas.get_height());
    bool sheer=tex.a>0.094 && tex.a<0.996;
    if (sheer!=glass) discard_fragment();
    if(!glass && max(delta.x,delta.y)>1.0) {
        float2 wh=float2(atlas.get_width(),atlas.get_height());
        float2 pos=v.uv*wh;
        float2 lo=floor(pos/18.0)*18.0+1.01;
        float2 radius=min(delta*.39,3.8);
        float4 sum=0.;
        for(int y=-1;y<=1;y++) for(int x=-1;x<=1;x++){
            float2 point=clamp(pos+float2(x,y)*radius,lo,lo+15.97);
            float4 s=atlas.sample(pixel,point/wh);
            sum+=float4(s.rgb*s.a,s.a);
        }
        tex=float4(sum.rgb/max(.001,sum.a),sum.a/9.);
    }
    if(tex.a<.094) discard_fragment();
    float lambert = saturate(dot(v.normal,sun)), direct=0;
    if (lambert>0) {
        constexpr sampler shade(coord::normalized,address::clamp_to_edge,filter::linear,compare_func::less_equal);
        float z = v.light.z - (.045+.055*(1.-lambert))/256.;
        for(int y=-1;y<=1;y++) for(int x=-1;x<=1;x++)
            direct += depth.sample_compare(shade,v.light.xy,z,int2(x,y))*(1./9.);
    }
    float sky=.64+.15*v.normal.y+.035*v.normal.z;
    float3 light = float3(.96,1.01,1.11)*sky + float3(1.12,1.015,.86)*(lambert*direct*.56);
    return float4(tex.rgb * pow(max(v.color,0.),float3(.68)) * light,tex.a);
}
vertex float4 skyVert(uint id [[vertex_id]]) {
    return float4(id==1?3.:-1.,id==2?3.:-1.,1.,1.);
}
fragment float4 skyFrag(float4 pos [[position]], constant float& h [[buffer(0)]]) {
    return float4((float3(123,181,231)+float3(102,58,20)*(pos.y/h))/255.,1.);
}

fragment float4 worldFrag(Out v [[stage_in]], texture2d<float> atlas [[texture(0)]], depth2d<float> depth [[texture(1)]]) {
    return shadeWorld(v,atlas,depth,false);
}
fragment float4 glassFrag(Out v [[stage_in]], texture2d<float> atlas [[texture(0)]], depth2d<float> depth [[texture(1)]]) {
    return shadeWorld(v,atlas,depth,true);
}
struct Line {float4 clip [[position]];float3 color;};
vertex Line outlineVert(uint id [[vertex_id]],uint instance [[instance_id]],
  device const float4* changes [[buffer(0)]],constant Camera& c [[buffer(1)]]) {
  uint a=id/8,b=(a+1)%3,d=(a+2)%3;
  float3 offset;
  offset[a]=(id&1)?.496:-.496;
  offset[b]=(id&2)?.496:-.496;
  offset[d]=(id&4)?.496:-.496;
  float4 data=changes[instance];
  float3 rel=data.xyz+offset-c.eye.xyz;
  float z=dot(c.forward.xyz,rel);
  Line out;
  out.clip=float4(dot(c.right.xyz,rel),dot(c.up.xyz,rel),z-.035,z);
  out.color=data.w<0?float3(1,.14,.21):data.w>0?float3(.1,1,.41):float3(1,.83,.03);
  return out;
}
fragment float4 outlineFrag(Line v [[stage_in]]) {return float4(v.color,.6);}
