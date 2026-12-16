package com.yumo.writer;
import android.app.*;
import android.os.*;
import android.content.*;
import android.webkit.*;
import android.view.*;
import android.util.AtomicFile;
import android.util.Base64;
import android.security.keystore.*;
import java.io.*;
import java.net.*;
import java.security.*;
import javax.crypto.*;
import javax.crypto.spec.*;
import javax.net.ssl.HttpsURLConnection;
import org.json.*;
import java.util.concurrent.*;
import static java.nio.charset.StandardCharsets.UTF_8;

public class Writer extends Activity {
 WebView web;
 ExecutorService pool=Executors.newFixedThreadPool(3);
 String pending,kind,output;
 protected void onCreate(Bundle b){
  super.onCreate(b);
  web=new WebView(this);
  android.widget.FrameLayout frame=new android.widget.FrameLayout(this);
  frame.setBackgroundColor(0xfff7f6f1);
  frame.addView(web);
  setContentView(frame);
  if(Build.VERSION.SDK_INT>=30)getWindow().setDecorFitsSystemWindows(false);
  getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
  frame.setOnApplyWindowInsetsListener((v,i)->{
   if(Build.VERSION.SDK_INT>=30){
    android.graphics.Insets insets=i.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.ime()|WindowInsets.Type.displayCutout());
    v.setPadding(insets.left,insets.top,insets.right,insets.bottom);
    return WindowInsets.CONSUMED;
   }
   v.setPadding(i.getSystemWindowInsetLeft(),i.getSystemWindowInsetTop(),i.getSystemWindowInsetRight(),i.getSystemWindowInsetBottom());
   return i.consumeSystemWindowInsets();
  });
  WebSettings s=web.getSettings();
  s.setJavaScriptEnabled(true);s.setAllowFileAccess(false);s.setAllowContentAccess(false);
  s.setSaveFormData(false);s.setBlockNetworkLoads(true);
  web.setWebViewClient(new WebViewClient(){
   public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){return true;}
  });
  web.addJavascriptInterface(new Bridge(),"Mobile");
  web.loadUrl("file:///android_asset/index.html");
 }
 public void onBackPressed(){web.evaluateJavascript("window.yumoBack?window.yumoBack():Mobile.leave()",null);}
 protected void onPause(){web.evaluateJavascript("window.saveNow?.()",null);super.onPause();}
 protected void onDestroy(){pool.shutdownNow();web.destroy();super.onDestroy();}
 static byte[] read(InputStream stream,int limit)throws Exception{
  try(InputStream in=stream;ByteArrayOutputStream data=new ByteArrayOutputStream()){
   byte[] buf=new byte[16384];int n;
   while((n=in.read(buf))!=-1){if(n+data.size()>limit)throw new IOException("文件过大");data.write(buf,0,n);}
   return data.toByteArray();
  }
 }
 void reply(String id,String result,String error){
  String js="window.receive("+JSONObject.quote(id)+","+JSONObject.quote(result)+","+JSONObject.quote(error)+")";
  runOnUiThread(()->{if(!isDestroyed())web.evaluateJavascript(js,null);});
 }
 SecretKey key() throws Exception{
  String alias="yumo.ai.v1";
  KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
  if(ks.containsAlias(alias))return (SecretKey)ks.getKey(alias,null);
  KeyGenerator gen=KeyGenerator.getInstance("AES","AndroidKeyStore");
  gen.init(new KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
   .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
  return gen.generateKey();
 }
 String open(String value)throws Exception{
  String[] parts=value.split(":");Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
  c.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(parts[0],2)));
  return new String(c.doFinal(Base64.decode(parts[1],2)),UTF_8);
 }
 String network(JSONObject params)throws Exception{
  String url=params.getString("url").replaceAll("/+$","");
  if(!url.endsWith("/chat/completions"))url+="/chat/completions";
  HttpsURLConnection h=(HttpsURLConnection)new URL(url).openConnection();
  try{
   h.setConnectTimeout(15000);h.setReadTimeout(120000);h.setInstanceFollowRedirects(false);
   h.setRequestMethod("POST");h.setRequestProperty("Content-Type","application/json; charset=utf-8");
   h.setRequestProperty("Authorization","Bearer "+open(params.getString("sealed")));
   h.setDoOutput(true);
   try(OutputStream out=h.getOutputStream()){out.write(params.getString("body").getBytes(UTF_8));}
   int code=h.getResponseCode();if(code!=200)throw new IOException("AI 请求失败 HTTP "+code);
   return new String(read(h.getInputStream(),8388608),UTF_8);
  }finally{h.disconnect();}
 }
 class Bridge {
  @JavascriptInterface public void leave(){runOnUiThread(()->moveTaskToBack(true));}
  @JavascriptInterface public String seal(String secret){
   try{
    Cipher c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.ENCRYPT_MODE,key());
    return Base64.encodeToString(c.getIV(),2)+":"+Base64.encodeToString(c.doFinal(secret.getBytes(UTF_8)),2);
   }catch(Exception e){return "";}
  }
  @JavascriptInterface public void send(String id,String action,String data){
   if(action.equals("net")||action.equals("load")||action.equals("store")){
    pool.execute(()->{
     try{
      if(action.equals("net")){reply(id,network(new JSONObject(data)),"");return;}
      AtomicFile f=new AtomicFile(new File(getFilesDir(),"library.json"));
      if(action.equals("load")){
       reply(id,f.getBaseFile().exists()||new File(getFilesDir(),"library.json.bak").exists()?new String(f.readFully(),UTF_8):"","");return;
      }
      FileOutputStream stream=f.startWrite();
      try{stream.write(data.getBytes(UTF_8));f.finishWrite(stream);}
      catch(Exception e){f.failWrite(stream);throw e;}
      reply(id,"ok","");
     }catch(Exception e){reply(id,"","操作失败 "+e.getMessage());}
    });return;
   }
   runOnUiThread(()->{
    if(pending!=null){reply(id,"","文件选择器正在使用中");return;}
    try{
     pending=id;kind=action;
     boolean save=action.equals("write");
     Intent i=new Intent(save?Intent.ACTION_CREATE_DOCUMENT:Intent.ACTION_OPEN_DOCUMENT);
     i.addCategory(Intent.CATEGORY_OPENABLE);
     i.setType(action.equals("image")?"image/*":"*/*");
     if(save){JSONObject obj=new JSONObject(data);output=obj.getString("data");i.putExtra(Intent.EXTRA_TITLE,obj.getString("name"));i.setType(obj.getString("mime"));}
     startActivityForResult(i,7);
    }catch(Exception e){pending=null;reply(id,"","无法打开文件选择器");}
   });
  }
 }
 protected void onActivityResult(int code,int status,Intent data){
  super.onActivityResult(code,status,data);
  if(code!=7||pending==null)return;
  String id=pending,mode=kind,payload=output;pending=output=null;
  if(status!=RESULT_OK||data==null){reply(id,"","");return;}
  pool.execute(()->{
   try{
    ContentResolver r=getContentResolver();
    if(mode.equals("write")){
     try(OutputStream out=r.openOutputStream(data.getData(),"wt")){out.write(payload.getBytes(UTF_8));}
     reply(id,"ok","");return;
    }
    boolean img=mode.equals("image");
    byte[] buf=read(r.openInputStream(data.getData()),img?2097152:67108864);
    String mime=r.getType(data.getData());
    if(img&&(mime==null||!mime.matches("image/(jpeg|png|gif|webp)")))throw new IOException("图片格式不支持");
    reply(id,img?"data:"+mime+";base64,"+Base64.encodeToString(buf,2):new String(buf,UTF_8),"");
   }catch(Exception e){reply(id,"","文件操作失败 "+e.getMessage());}
  });
 }
}
