"""Subject Zero local production front door. All media uses the approved guarded renderer."""
from pathlib import Path
import argparse,json,sys,subprocess
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'engine'))
from v74_contract import load,ContractError
from v74_media import canonical
from v76_creative import compile_brief,creative_review,score,ideas,draft,attach_research
from v76_production import Episode,GateError,RenderError,episode_lock,immutable
from v76_retention import history,import_retention,feedback,metadata,final_review,reviewed_status
from v77_story_quality import evaluate,prior_episodes

def show(value):print(json.dumps(value,ensure_ascii=False,indent=2))
def output(path,value):
    if path:immutable(path,value);print('SAVED:',path)
    else:show(value)

def story_quality(episode,assessment_path):
    assessment=load(assessment_path) if assessment_path is not None else None
    return evaluate(episode.brief,prior_episodes(episode.root,episode.brief),assessment)

def approve_reviewed_story(episode,args,research_path):
    # Serialize checks against the cross-episode history through approval commit.
    with episode_lock(episode.dir.parent.parent):
        if (episode.approvals/'story.json').is_file():
            episode.require_story(quality_required=True)
            return episode.approve_story(args.repo,args.approver,research_path)
        quality=story_quality(episode,args.assessment)
        if quality['decision']!='PASS':
            raise GateError(f"Story quality {quality['decision']}: {', '.join(quality['reasons'])}. Review with story-qc.")
        return episode.approve_story(args.repo,args.approver,research_path,quality_report=quality)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True)
    i=sub.add_parser('ideas');i.add_argument('--research',type=Path,required=True);i.add_argument('--out',type=Path)
    d=sub.add_parser('draft');d.add_argument('--ideas',type=Path,required=True);d.add_argument('--idea',required=True);d.add_argument('--id',required=True);d.add_argument('--out',type=Path);d.add_argument('--repo',type=Path)
    q=sub.add_parser('story-qc',help='Evaluate spoken story quality before synthesis')
    q.add_argument('brief',type=Path);q.add_argument('--assessment',type=Path)
    release=sub.add_parser('release-qc',help='Audit or record owner-approved local release eligibility')
    release.add_argument('brief',type=Path)
    evidence=release.add_mutually_exclusive_group()
    evidence.add_argument('--intake',type=Path)
    evidence.add_argument('--template-out',type=Path)
    evidence.add_argument('--verify-manifest',type=Path)
    release.add_argument('--approve-report-sha256')
    release.add_argument('--approver')
    for name in ('check','approve','run','status','legacy-preview'):
        s=sub.add_parser(name);s.add_argument('brief',type=Path)
        if name=='check':s.add_argument('--compare',type=Path,action='append',default=[],help='Compare coarse shot structure with another schema-2 brief')
        if name=='status':s.add_argument('--for-queue',action='store_true')
        if name=='run':
            s.add_argument('--queue-stage',choices=('run_preview','run_final'))
            s.add_argument('--expected-brief-sha256')
        if name in ('check','approve'):
            s.add_argument('--repo',type=Path);s.add_argument('--research',type=Path)
        if name=='approve':
            g=s.add_mutually_exclusive_group(required=True);g.add_argument('--story',action='store_true');g.add_argument('--preview',action='store_true');g.add_argument('--final',action='store_true');s.add_argument('--preview-sha256');s.add_argument('--final-sha256');s.add_argument('--approver',default='owner')
            s.add_argument('--assessment',type=Path,help='Narration assessment for a new story approval')
    h=sub.add_parser('history');h.add_argument('--id')
    r=sub.add_parser('retention');r.add_argument('brief',type=Path);r.add_argument('--csv',type=Path,required=True);r.add_argument('--axis',choices=['seconds','percent'],required=True);r.add_argument('--retention-unit',choices=['ratio','percent'],required=True);r.add_argument('--fixture',action='store_true');r.add_argument('--out',type=Path);r.add_argument('--position-column');r.add_argument('--retention-column');r.add_argument('--cohort');r.add_argument('--start-date');r.add_argument('--end-date');r.add_argument('--views',type=int);r.add_argument('--video-url');r.add_argument('--posted-date')
    f=sub.add_parser('feedback');f.add_argument('brief',type=Path);f.add_argument('--analysis',type=Path,required=True);f.add_argument('--out',type=Path)
    a=p.parse_args(argv)
    try:
        if a.cmd=='history':show(history(ROOT,a.id));return 0
        if a.cmd=='ideas':output(a.out,ideas(a.research));return 0
        if a.cmd=='draft':
            b=draft(load(a.ideas),a.idea,a.id)
            if a.repo:show(score(b,{},a.repo))
            output(a.out,b);return 0
        b=load(a.brief)
        if a.cmd=='story-qc':
            try:
                episode=Episode(ROOT,b)
            except ContractError as exc:
                show(dict(schema=1,decision='REJECT',reasons=[f'INVALID_BRIEF: {exc}']));return 2
            quality=story_quality(episode,a.assessment);show(quality)
            return 0 if quality['decision']=='PASS' else 2
        if isinstance(b,dict) and type(b.get('schema')) is int and b['schema']==1:
            import v73_director as v73
            if a.cmd=='check':
                if a.compare:p.error('--compare requires a schema-2 brief')
                story=v73.build(b);show({'legacy_schema':1,'production_sha256':canonical(story),'hook_scores':score(b,{},a.repo).get('hook_scores') if a.repo else None,'note':'Legacy renderer only; re-author explicitly for schema-2 approval.'});return 0
            if a.cmd=='legacy-preview':
                # V7.2 is preserved, not launched without the current thermal guard.
                story=v73.build(b);path=ROOT/'stories'/('legacy_'+canonical(story)+'.json');immutable(path,story)
                print('Validated legacy scene file:',path);print('Use the historical V7.2 command only if you explicitly intend the legacy path; V7.6 safety/approval does not cover it.');return 0
            raise GateError('Legacy brief is not eligible for V7.6 approval. Use check or explicitly re-author as schema 2.')
        if a.cmd=='legacy-preview':raise GateError('Legacy command only accepts V7.3 schema 1')
        e=Episode(ROOT,b)
        if a.cmd=='release-qc':
            from release_qc import approve_release,audit_release,verified_publish_manifest
            if a.approve_report_sha256 or a.approver:
                if not (a.intake and a.approve_report_sha256 and a.approver):
                    p.error('Release approval requires --intake, --approve-report-sha256 and --approver')
                path=approve_release(e,load(a.intake),a.approve_report_sha256,a.approver)
                show(dict(state='eligible_for_authorized_upload',manifest=str(path)))
                return 0
            if a.verify_manifest:
                show(verified_publish_manifest(e,a.verify_manifest));return 0
            report,template=audit_release(e,load(a.intake) if a.intake else None)
            if a.template_out:immutable(a.template_out,template)
            show(dict(report=report,report_sha256=canonical(report),
                      template=str(a.template_out) if a.template_out else template if a.intake is None else None))
            return 2 if report['decision']=='blocked' else 0
        if a.cmd=='retention':
            show(import_retention(e,a.csv,a.axis,a.retention_unit,a.fixture,metadata(a.cohort,a.start_date,a.end_date,a.views,a.video_url,a.posted_date),a.out,a.position_column,a.retention_column));return 0
        if a.cmd=='feedback':show(feedback(e,a.analysis,a.out));return 0
        research_path=getattr(a,'research',None)
        if research_path is None and b.get('research_refs') and a.brief.with_name('research.json').is_file():research_path=a.brief.with_name('research.json')
        if a.cmd=='check':
            pub=attach_research(b,score(b,e.publishing,a.repo),research_path)
            comparisons=[compile_brief(load(path))[0] for path in a.compare]
            show({**e.hashes,'direction':e.direction,'publishing':pub,
                  'creative_review':creative_review(e.story,e.direction,comparisons),
                  'note':'Creative findings are advisory. Review runtime timing and visibility in playback.'})
            return 0
        if a.cmd=='approve':
            if a.assessment and not a.story:p.error('--assessment requires --story')
            if a.story:
                if a.preview_sha256 or a.final_sha256:p.error('Media hashes only apply to media approval')
                show(approve_reviewed_story(e,a,research_path))
            elif a.final:
                if not a.final_sha256 or a.preview_sha256 or a.repo or a.research:p.error('--final requires --final-sha256 only')
                show(final_review(e,a.final_sha256,a.approver))
            else:
                if not a.preview_sha256 or a.final_sha256 or a.repo or a.research:p.error('--preview requires --preview-sha256 and does not accept --repo or --research')
                show(e.approve_preview(a.preview_sha256,a.approver))
        elif a.cmd=='run':
            if a.queue_stage or a.expected_brief_sha256:
                if not a.queue_stage or e.hashes['brief_sha256']!=a.expected_brief_sha256:
                    raise GateError('Queued brief revision or stage does not match')
            show(reviewed_status(e,e.run(quality_required=True,stage=a.queue_stage)))
        elif a.for_queue:
            status=reviewed_status(e,e.status(quality_required=True))
            if status['next']=='approve_story' and (e.approvals/'story.json').exists():
                status['evidence_note']=status['story_gate']
            show(status)
        else:show(reviewed_status(e))
        return 0
    except RenderError as exc:print(exc,file=sys.stderr);return exc.code
    except (ContractError,GateError,ValueError,KeyError,TypeError,AttributeError) as exc:print('PRODUCTION_STOP:',exc,file=sys.stderr);return 2
    except (OSError,subprocess.SubprocessError) as exc:print('DEPENDENCY_STOP:',exc,file=sys.stderr);return 3
    except KeyboardInterrupt:return 130
    except RuntimeError as exc:print('PRODUCTION_STOP:',exc,file=sys.stderr);return 3 if 'writer is active' in str(exc) else 4
if __name__=='__main__':sys.exit(main())
