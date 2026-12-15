// Java 1.20.1 runtime adapter. See docs/survival.md for the pinned symbols.
import java.io.*;
import java.lang.reflect.*;
import java.util.*;

public class Vanilla {
    private static final Map<gu,dcb> cells=new HashMap<>();
    private static PrintWriter report;
    private static boolean airOutside;
    private static int x0,y0,z0,w,h,d;
    private static gu queried;
    private static int ticks;

    static dcb read(gu p) {
        if (!airOutside && (p.u()<x0 || p.u()>=x0+w || p.v()<y0 || p.v()>=y0+h || p.w()<z0 || p.w()>=z0+d)) {
            queried=p;
            throw new UnsupportedOperationException("outside");
        }
        queried=p;
        return cells.getOrDefault(p,cpn.a(0));
    }

    static Object access(Object obj, Method f, Object[] args) {
        if (f.getName().equals("M") && args==null && f.getReturnType()==int.class) return 15;
        if (args!=null && args.length==1 && args[0] instanceof gu p) {
            switch(f.getName()) {
                case "a_": return read(p);
                case "b_": return read(p).u();
                case "t": return read(p).i();
            }
        }
        if (f.getReturnType()==void.class && f.getName().equals("a") && args!=null &&
            args.length>=3 && args[0] instanceof gu && args[2] instanceof Integer) {
            ticks++;
            return null;
        }
        throw new UnsupportedOperationException(f.toString());
    }

    static void issue(gu p,String code,gu q,int target) {
        report.printf("%d %d %d %s %d %d %d %d%n",p.u(),p.v(),p.w(),code,q.u(),q.v(),q.w(),target);
    }

    static void check(DataInputStream input) throws Exception {
        x0=input.readInt(); y0=input.readInt(); z0=input.readInt();
        w=input.readInt(); h=input.readInt(); d=input.readInt();
        for(int i=x0;i<x0+w;i++) for(int j=y0;j<y0+h;j++) for(int k=z0;k<z0+d;k++) {
            int id=input.readInt();
            if(id!=0){
                dcb s=cpn.a(id);
                if(cpn.i(s)!=id) throw new IOException("Registry mismatch: "+id);
                cells.put(new gu(i,j,k),s);
            }
        }
        var level=(cmn)Proxy.newProxyInstance(Vanilla.class.getClassLoader(),new Class<?>[]{cmn.class},Vanilla::access);
        var grass=cxe.class.getDeclaredMethod("b",dcb.class,cmp.class,gu.class);
        grass.setAccessible(true);
        var leaves=ctu.class.getDeclaredMethod("a",dcb.class,cmn.class,gu.class);
        leaves.setAccessible(true);

        for(var entry:cells.entrySet()){
            gu p=entry.getKey();
            dcb s=entry.getValue();
            queried=p;
            ticks=0;
            try {
                if(!s.a((cmp)level,p)) {
                    if(s.b() instanceof cww) {
                        gu below=p.a(ha.a);
                        var next=s.a(ha.a,read(below),level,p,below);
                        issue(p,"support",below,cpn.i(next));
                    } else issue(p,"support",queried,-1);
                    continue;
                }
                if(s.b() instanceof csf && csf.h(read(p.a(ha.a)))) issue(p,"gravity",p.a(ha.a),-1);
                if(s.b() instanceof cxe && !(boolean)grass.invoke(null,s,level,p))
                    issue(p,"cover",p.a(ha.b),-1);
                if(s.b() instanceof ctu) {
                    var settled=(dcb)leaves.invoke(null,s,level,p);
                    if(settled!=s) issue(p,"leaves",p,cpn.i(settled));
                }
                for(ha dir:ha.values()) {
                    gu q=p.a(dir);
                    // The direction and neighbour passed by updateShape are local inputs.
                    var t=s.a(dir,cells.getOrDefault(q,cpn.a(0)),level,p,q);
                    if(t!=s) {
                        issue(p,"shape",q,cpn.i(t));
                        break;
                    }
                }
                if(s.b() instanceof cww) issue(p,"snow_light",p,-1);
                if(ticks>0 && !(s.b() instanceof csf || s.b() instanceof ctu))
                    issue(p,"scheduled",p,-1);
            } catch (Exception e) {
                var root=(e instanceof InvocationTargetException)?e.getCause():e;
                issue(p,"outside".equals(root.getMessage())?"context":"unmodeled",queried,-1);
            }
        }
        report.println("checked "+cells.size());
    }

    static <T> void loadTags(akq resources,hr<T> registry,String path) {
        var lookup = new anm<he<T>>(id->registry.b(acp.a(registry.c(),id)),path);
        Map<anl<T>,List<he<T>>> tags = new HashMap<>();
        lookup.b(resources).forEach((id,values)->tags.put(anl.a(registry.c(),id),List.copyOf(values)));
        registry.a(tags);
    }

    public static void main(String[] args) throws Exception {
        aa.a();
        acs.a();
        var getPack=akl.class.getDeclaredMethod("b");
        getPack.setAccessible(true);
        try(var manager=new akq(ajm.b,List.of((ajo)getPack.invoke(null)))){
            loadTags(manager,jb.f,"tags/blocks");
            loadTags(manager,jb.d,"tags/fluids");
        }
        if (!jb.f.a(new acq("dirt")).n().a(amw.af)) throw new IllegalStateException("Vanilla tags missing");
        try(var output=new PrintWriter(args[1])){
            report=output;
            if(args[0].equals("catalog")){
                for(int i=0;i<24135;i++){
                    dcb s=cpn.a(i);
                    if(cpn.i(s)!=i) throw new IllegalStateException("Bad state id");
                    report.printf("%d\t%s\t%s\t%s\t%s%n",i,s.b(),s.b().getClass().getName(),s.b().k(),s.v());
                }
            } else {
                airOutside=args[0].equals("air");
                check(new DataInputStream(new BufferedInputStream(System.in)));
            }
            if(report.checkError()) throw new IOException("Incomplete report");
        }
    }
}
