"""Production footer measurement/layout with deterministic view geometry.

This checks full bounds after live-label growth and narrow-layout wrapping.
Font rasterization and actual Android touch/focus remain device checks.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'games/totk/android/java/com/aure/totk/setup'

FRAMEWORK = r'''
import java.util.*;
class Context {}
class Theme { static float scale=1; static int u(float x){return Math.round(x*scale);} }
class View {
    static final int GONE=8; int visibility, mw,mh,l,t,r,b;
    static class MeasureSpec {
        static final int EXACTLY=1<<30,AT_MOST=2<<30,UNSPECIFIED=0;
        static int makeMeasureSpec(int size,int mode){return size|mode;}
        static int getSize(int spec){return spec&0x3fffffff;}
        static int getMode(int spec){return spec&0xc0000000;}
    }
    int getVisibility(){return visibility;}
    int getMeasuredWidth(){return mw;} int getMeasuredHeight(){return mh;}
    static int resolveSize(int size,int spec){return MeasureSpec.getMode(spec)==MeasureSpec.AT_MOST?Math.min(size,MeasureSpec.getSize(spec)):size;}
    void measure(int w,int h){onMeasure(w,h);}
    protected void onMeasure(int w,int h){}
    void setMeasuredDimension(int w,int h){mw=w;mh=h;}
    void layout(int l,int t,int r,int b){this.l=l;this.t=t;this.r=r;this.b=b;onLayout(true,l,t,r,b);}
    protected void onLayout(boolean changed,int l,int t,int r,int b){}
}
class ViewGroup extends View {
    static class LayoutParams {LayoutParams(int w,int h){}}
    final List<View> children=new ArrayList<>();
    ViewGroup(Context context){}
    void addView(View view,LayoutParams params){children.add(view);}
    int getChildCount(){return children.size();} View getChildAt(int i){return children.get(i);}
}
class Widgets {
    static final class Prompt extends View {
        int width,height=38;
        Prompt(int width){this.width=width;}
        @Override protected void onMeasure(int ws,int hs){
            int max=MeasureSpec.getSize(ws),wanted=Theme.u(width);
            setMeasuredDimension(Math.min(wanted,max),Theme.u(height)*Math.max(1,(wanted+max-1)/max));
        }
    }
'''

PROBE = r'''
public final class PromptLayoutProbe {
    static void check(boolean yes,String message){if(!yes)throw new AssertionError(message);}
    static void layout(Widgets.PromptBar bar,int width){
        bar.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(1000,View.MeasureSpec.AT_MOST));
        bar.layout(0,0,width,bar.getMeasuredHeight());
        for(View child:bar.children)if(child.visibility!=View.GONE){
            check(child.l>=0&&child.r<=width&&child.t>=0&&child.b<=bar.mh,"footer label or touch bounds outside inset");
            check(child.r-child.l==child.mw&&child.b-child.t==child.mh,"footer clipped measured label");
        }
        for(int i=0;i<bar.children.size();i++)for(int j=i+1;j<bar.children.size();j++){
            View a=bar.children.get(i),b=bar.children.get(j);
            if(a.visibility==View.GONE||b.visibility==View.GONE)continue;
            check(a.r<=b.l||b.r<=a.l||a.b<=b.t||b.b<=a.t,"footer prompts overlap");
        }
    }
    public static void main(String[] args){
        for(float scale:new float[]{1,1240f/1920,1280f/1920}){
            Theme.scale=scale;Widgets.PromptBar bar=new Widgets.PromptBar(new Context());
            bar.add(new Widgets.Prompt(156));bar.add(new Widgets.Prompt(150));bar.add(new Widgets.Prompt(110));
            Widgets.Prompt action=new Widgets.Prompt(175);bar.add(action);
            int width=Theme.u(1780);
            for(int labelWidth:new int[]{175,225,390,435,225,175}){
                action.width=labelWidth;layout(bar,width);
                check(action.r==width&&action.b==bar.mh,"live action lost right/bottom anchor after resize");
                check(bar.mh==Theme.u(38),"ordinary labels needlessly wrapped");
            }
            action.width=1300;layout(bar,width);
            check(bar.mh>Theme.u(38)&&action.r==width,"wide labels did not wrap preceding hints above action");
            bar.children.get(1).visibility=View.GONE;layout(bar,width);
            action.width=2100;layout(bar,width);
            check(action.r==width&&action.mh>Theme.u(38),"single oversized label was clipped rather than measured to available width");
        }
        System.out.println("passed dynamic footer bounds and wrapping");
    }
}
'''


class PromptLayoutTests(unittest.TestCase):
    def test_live_action_remains_inside_insets_and_hints_wrap_without_overlap(self):
        java, javac = shutil.which('java'), shutil.which('javac')
        if not java or not javac:
            self.skipTest('host JDK required')
        source = (JAVA / 'Widgets.java').read_text()
        bar = source.split('    static final class PromptBar extends ViewGroup {', 1)[1].split('    /** One bottom prompt:', 1)[0]
        production = '    static final class PromptBar extends ViewGroup {' + bar
        with tempfile.TemporaryDirectory(prefix='totk-prompt-layout-') as work:
            path = Path(work) / 'PromptLayoutProbe.java'
            path.write_text(FRAMEWORK + production + '}\n' + PROBE)
            for command in ([javac, '--release', '17', '-d', work, str(path)], [java, '-cp', work, 'PromptLayoutProbe']):
                result = subprocess.run(command, text=True, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('passed dynamic footer bounds', result.stdout)
        activity = (JAVA / 'SetupActivity.java').read_text()
        footer = activity.split('private void prompts(', 1)[1].split('private Widgets.Prompt prompt(', 1)[0]
        self.assertIn('70, 1026, 1780, Widgets.Board.WRAP, Widgets.Board.START, Widgets.Board.END', footer)
        self.assertIn('row.add(prompt)', footer)
