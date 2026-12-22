/**
 * MediaPipe Face Mesh (Apache-2.0) finds the face in a photo. It is a ready-made WebAssembly program that is copied into the app.
 * Its glue code builds functions from text, which a strict page forbids. Here those three functions are replaced by ordinary
 * closures that do the same, so that the Studio can keep a content security policy without "unsafe-eval".
 */
import { cpSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const NAMED = `function createNamedFunction(name,body){name=makeLegalFunctionName(name);var f=function(){return body.apply(this,arguments)};Object.defineProperty(f,"name",{value:name});return f}`;
const INVOKER = `function craftInvokerFunction(humanName,argTypes,classType,cppInvokerFunc,cppTargetFunc){
argTypes=argTypes.slice();var argCount=argTypes.length;
if(argCount<2){throwBindingError("argTypes array size mismatch! Must at least get return value and 'this' types!")}
var isMethod=argTypes[1]!==null&&classType!==null,stack=false,expected=argCount-2,returns=argTypes[0].name!=="void";
for(var i=1;i<argCount;++i){if(argTypes[i]!==null&&argTypes[i].destructorFunction===undefined){stack=true;break}}
return createNamedFunction(humanName,function(){
if(arguments.length!==expected){throwBindingError("function "+humanName+" called with "+arguments.length+" arguments, expected "+expected+" args!")}
var destructors=stack?[]:null,wired=[],i;
if(isMethod){wired.push(argTypes[1].toWireType(destructors,this))}
for(i=0;i<expected;++i){wired.push(argTypes[i+2].toWireType(destructors,arguments[i]))}
var rv=cppInvokerFunc.apply(null,[cppTargetFunc].concat(wired));
if(stack){runDestructors(destructors)}
else{for(i=isMethod?1:2;i<argCount;++i){if(argTypes[i].destructorFunction!==null){argTypes[i].destructorFunction(wired[i-(isMethod?1:2)])}}}
if(returns){return argTypes[0].fromWireType(rv)}})}`;
const CALLER = `function __emval_get_method_caller(argCount,argTypes){
var types=__emval_lookupTypes(argCount,argTypes),retType=types[0];
var signatureName=retType.name+"_$"+types.slice(1).map(function(t){return t.name}).join("_")+"$";
return __emval_addMethodCaller(createNamedFunction("methodCaller_"+signatureName,function(handle,name,destructors,args){
var offset=0,list=[],i;
for(i=1;i<argCount;++i){list.push(types[i].readValueFromPointer(args+offset));offset+=types[i]["argPackAdvance"]}
var rv=handle[name].apply(handle,list);
for(i=1;i<argCount;++i){if(types[i]["deleteObject"]){types[i]["deleteObject"](list[i-1])}}
if(!retType.isVoid){return retType.toWireType(destructors,rv)}}))}`;

export function withoutEval(code: string): string {
  const swap = (name: string, next: string, by: string) => {
    const from = code.indexOf(`function ${name}(`), to = code.indexOf(next, from);
    if (from < 0 || to < 0) throw new Error(`Face Mesh has changed: ${name} was not found. Check ui/face-finder.ts.`);
    code = code.slice(0, from) + by + code.slice(to);
  };
  swap("createNamedFunction", "var emval_free_list", NAMED);
  swap("craftInvokerFunction", "function heap32VectorToArray(", INVOKER);
  swap("__emval_get_method_caller", "function __emval_incref(", CALLER);
  if (/new Function|new_\(Function|\beval\(/.test(code)) throw new Error("Face Mesh still builds functions from text. Check ui/face-finder.ts.");
  return `/* Changed for OpenAvatar Studio: functions are closures instead of evaluated text. See ui/face-finder.ts. */\n${code}`;
}

const FILES = ["face_mesh.js", "face_mesh.binarypb", "face_mesh_solution_packed_assets.data", "face_mesh_solution_packed_assets_loader.js",
  "face_mesh_solution_simd_wasm_bin.js", "face_mesh_solution_simd_wasm_bin.wasm", "face_mesh_solution_wasm_bin.js", "face_mesh_solution_wasm_bin.wasm"];

export function copyFaceFinder(to: string): void {
  const from = resolve(import.meta.dirname, "node_modules/@mediapipe/face_mesh");
  if (!existsSync(from)) throw new Error("Run npm ci first.");
  mkdirSync(to, { recursive: true });
  for (const f of FILES) {
    if (/_wasm_bin\.js$/.test(f)) writeFileSync(resolve(to, f), withoutEval(readFileSync(resolve(from, f), "utf8")));
    else cpSync(resolve(from, f), resolve(to, f));
  }
}
