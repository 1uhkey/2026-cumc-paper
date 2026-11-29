function report = run_numerical_review(outdir, sourceDir, inputDir)
if ~isfolder(outdir), mkdir(outdir); end
report = struct('created_at', char(datetime('now')), 'matlab_version', version, ...
    'linprog_path', which('linprog'), 'intlinprog_path', which('intlinprog'));
report.scope = ['Q1 uses previously independently constructed MATLAB matrices; ' ...
    '88 rolling LPs use Python-exported matrices. KKT and selected MILP comparisons ' ...
    'certify these planning LPs, not global optimality of the rolling policy. ' ...
    'Boundary tests are artificial diagnostic instances, not empirical observations.'];
report.tolerances = struct('primal',1e-6,'stationarity',1e-7, ...
    'complementarity',1e-5,'objective_gap_yuan',1e-4,'dual_sign',1e-8);
assert(contains(strrep(lower(which('linprog')),'\','/'), '/toolbox/optim/'));
assert(contains(strrep(lower(which('intlinprog')),'\','/'), '/toolbox/optim/'));
q1 = load(fullfile(sourceDir,'installed_linprog_run','q1_matlab_independently_built_matrices.mat'));
q1.case_id = 'q1_independently_built'; q1.mode = 'q1'; q1.date = 'attachment1';
supplied = load(fullfile(sourceDir,'representative_lp_cases.mat'),'cases');
problems = [{q1}; supplied.cases(:)];
certificates = cell(numel(problems),1); solutions = cell(size(certificates));
duals = cell(size(certificates));
for k = 1:numel(problems)
    p = normalizeProblem(problems{k});
    [certificates{k}, solutions{k}, duals{k}] = certifyLP(p, report.tolerances);
end
report.lp_certificates = certificates;
report.lp_count = numel(certificates);
report.lp_pass_count = sum(cellfun(@(x)x.passed, certificates));
report.max_primal_residual = max(cellfun(@(x)x.primal_violation,certificates));
report.max_stationarity_residual = max(cellfun(@(x)x.stationarity_residual,certificates));
report.max_complementarity_residual = max(cellfun(@(x)x.complementarity_residual,certificates));
report.max_primal_dual_gap_yuan = max(cellfun(@(x)x.primal_dual_gap,certificates));
report.raw_simultaneous_lp_count = sum(cellfun(@(x)x.simultaneous_slots>0,certificates));
save(fullfile(outdir,'native_lp_primal_dual_certificates.mat'),'solutions','duals','certificates');
writeJson(fullfile(outdir,'numerical_review_results.json'),report);
fprintf('KKT finished: %d/%d passed.\n',report.lp_pass_count,report.lp_count);
chosen = 1;
for regime = ["fixed_","variable_"]
    for mode = ["initial","fixed","adjust"]
        idx = find(cellfun(@(x)startsWith(string(x.case_id),regime) && ...
            strcmp(string(x.mode),mode),problems),1);
        if ~isempty(idx), chosen(end+1)=idx; end %#ok<AGROW>
    end
    for dt = ["2025-03-20","2025-06-21","2025-09-23","2025-12-21"]
        idx = find(cellfun(@(x)startsWith(string(x.case_id),regime) && ...
            strcmp(string(x.date),dt) && strcmp(string(x.mode),'adjust'),problems),1,'last');
        if ~isempty(idx), chosen(end+1)=idx; end %#ok<AGROW>
    end
end
chosen = unique([chosen,find(cellfun(@(x)x.simultaneous_slots>0,certificates))']);
milpReports=cell(numel(chosen),1); milpSolutions=cell(size(milpReports));
for j=1:numel(chosen)
    k=chosen(j); p=normalizeProblem(problems{k});
    [milpReports{j},milpSolutions{j}]=compareMILP(p,solutions{k},certificates{k}.objective);
    fprintf('MILP %d/%d %s: flag=%d gap=%g\n',j,numel(chosen),p.case_id, ...
        milpReports{j}.exitflag,milpReports{j}.objective_minus_lp);
end
report.milp_comparisons=milpReports; report.milp_count=numel(milpReports);
report.milp_pass_count=sum(cellfun(@(x)x.passed,milpReports));
report.max_milp_lp_objective_difference=max(cellfun(@(x)abs(x.objective_minus_lp),milpReports));
save(fullfile(outdir,'native_exclusive_milp_solutions.mat'),'chosen','milpReports','milpSolutions');
writeJson(fullfile(outdir,'numerical_review_results.json'),report);
raw=readmatrix(fullfile(inputDir,'附件1.xlsx'),'Range','B2:D145','UseExcel',false);
p=raw(:,1); L=raw(:,2)/6; V=raw(:,3)/6;
tests={}; expected=[]; descriptions={};
tests{end+1}=buildBoundary('attachment1_no_storage',p,L,V,.9,0,1200,10800,6000);
expected(end+1)=sum(p.*max(L-V,0));
descriptions{end+1}='Counterfactual: original attachment 1, battery disabled; exact direct-purchase formula.';
tests{end+1}=buildBoundary('zero_pv_constant_price_eta09',.8*ones(144,1),L,zeros(144,1),.9,5000/6,1200,10800,6000);
expected(end+1)=.8*sum(L);
descriptions{end+1}='Constructed perturbation of attachment load: zero PV and constant positive price; lossy storage cannot save money with equal end SOC.';
tests{end+1}=buildBoundary('zero_pv_constant_price_eta1',.8*ones(144,1),L,zeros(144,1),1,5000/6,1200,10800,6000);
expected(end+1)=.8*sum(L);
descriptions{end+1}='Constructed perturbation: zero PV, constant price, lossless storage; cost invariant under feasible time shifts.';
tests{end+1}=buildBoundary('two_period_lossless_arbitrage',[1;2],[0;1],[0;0],1,2,0,2,0);
expected(end+1)=1;
descriptions{end+1}='Fully synthetic two-period analytic instance: lossless storage shifts one unit from cheap to costly period.';
tests{end+1}=buildBoundary('two_period_eta09_roundtrip',[1;2],[0;1],[0;0],.9,2,0,2,0);
expected(end+1)=1/.9^2;
descriptions{end+1}='Fully synthetic: charge/discharge efficiency 0.9 each implies round-trip efficiency 0.81.';
tests{end+1}=buildBoundary('two_period_eta05_no_arbitrage',[1;2],[0;1],[0;0],.5,2,0,2,0);
expected(end+1)=2;
descriptions{end+1}='Fully synthetic: losses make storage transfer more expensive than buying in period 2.';
tests{end+1}=buildBoundary('pv_covers_every_interval',p,L,L+10,.9,5000/6,1200,10800,6000);
expected(end+1)=0;
descriptions{end+1}='Constructed perturbation: PV exceeds demand in every slot, disposal permitted, zero grid cost expected.';
boundaryReports=cell(numel(tests),1); boundarySolutions=cell(size(boundaryReports));
for j=1:numel(tests)
    [r,x]=certifyLP(tests{j},report.tolerances);
    r.data_status=descriptions{j};r.expected_analytic_objective=expected(j);
    r.analytic_objective_error=abs(r.objective-expected(j));
    r.passed=r.passed && r.analytic_objective_error<1e-4;
    boundaryReports{j}=r;boundarySolutions{j}=x;
end
report.boundary_tests=boundaryReports;report.boundary_count=numel(boundaryReports);
report.boundary_pass_count=sum(cellfun(@(x)x.passed,boundaryReports));
report.all_passed=report.lp_pass_count==report.lp_count && ...
    report.milp_pass_count==report.milp_count && report.boundary_pass_count==report.boundary_count;
save(fullfile(outdir,'constructed_boundary_tests.mat'),'tests','boundaryReports','boundarySolutions');
writeJson(fullfile(outdir,'numerical_review_results.json'),report);
fprintf('NUMERICAL_REVIEW_DONE: KKT=%d/%d, MILP=%d/%d, boundaries=%d/%d.\n', ...
    report.lp_pass_count,report.lp_count,report.milp_pass_count,report.milp_count, ...
    report.boundary_pass_count,report.boundary_count);
end
function p=normalizeProblem(p)
for key={'f','b','beq','lb','ub'}
    p.(key{1})=p.(key{1})(:);
end
p.T=144;p.eta=.9;
end
function [r,x,lambda]=certifyLP(p,tol)
opts=optimoptions('linprog','Display','none');
[x,obj,flag,info,lambda]=linprog(p.f,p.A,p.b,p.Aeq,p.beq,p.lb,p.ub,opts);
assert(flag>0,'NumericalAudit:LPFailed','%s: %s',p.case_id,info.message);
lo=isfinite(p.lb);hi=isfinite(p.ub);
ineqSlack=p.b-p.A*x;eqResidual=p.Aeq*x-p.beq;
stationarity=p.f+p.A'*lambda.ineqlin+p.Aeq'*lambda.eqlin-lambda.lower+lambda.upper;
dualObj=-p.b'*lambda.ineqlin-p.beq'*lambda.eqlin + ...
    p.lb(lo)'*lambda.lower(lo)-p.ub(hi)'*lambda.upper(hi);
r=struct('case_id',p.case_id,'objective',obj,'exitflag',flag,'algorithm',info.algorithm);
r.primal_violation=max([0;-ineqSlack;abs(eqResidual);p.lb(lo)-x(lo);x(hi)-p.ub(hi)]);
r.stationarity_residual=max(abs(stationarity));
r.dual_sign_violation=max([0;-lambda.ineqlin;-lambda.lower;-lambda.upper]);
r.infinite_bound_multiplier_residual=max([0;abs(lambda.lower(~lo));abs(lambda.upper(~hi))]);
r.complementarity_residual=max([0;abs(lambda.ineqlin.*ineqSlack); ...
    abs(lambda.lower(lo).*(x(lo)-p.lb(lo)));abs(lambda.upper(hi).*(p.ub(hi)-x(hi)))]);
r.dual_objective=dualObj;r.primal_dual_gap=abs(obj-dualObj);
r.simultaneous_slots=sum(x(p.T+(1:p.T))>1e-7 & x(2*p.T+(1:p.T))>1e-7);
r.charge_kWh=sum(x(p.T+(1:p.T)));r.discharge_kWh=sum(x(2*p.T+(1:p.T)));
r.passed=r.primal_violation<tol.primal && r.stationarity_residual<tol.stationarity && ...
    r.dual_sign_violation<tol.dual_sign && r.infinite_bound_multiplier_residual<tol.dual_sign && ...
    r.complementarity_residual<tol.complementarity && r.primal_dual_gap<tol.objective_gap_yuan;
end
function [r,x]=compareMILP(p,xlp,objlp)
n=numel(p.f);T=p.T;ic=T+(1:T);id=2*T+(1:T);
extra=spalloc(2*T,n+T,4*T);
for t=1:T
    extra(t,ic(t))=1;extra(t,n+t)=-p.ub(ic(t));
    extra(T+t,id(t))=1;extra(T+t,n+t)=p.ub(id(t));
end
A=[p.A,sparse(size(p.A,1),T);extra];b=[p.b;zeros(T,1);p.ub(id)];
Ae=[p.Aeq,sparse(size(p.Aeq,1),T)];lb=[p.lb;zeros(T,1)];ub=[p.ub;ones(T,1)];
opts=optimoptions('intlinprog','Display','off','RelativeGapTolerance',1e-9, ...
    'AbsoluteGapTolerance',1e-6,'MaxTime',60);
xclean=xlp;delta=min(xclean(ic),xclean(id)/(p.eta^2));
xclean(ic)=xclean(ic)-delta;xclean(id)=xclean(id)-p.eta^2*delta;
x0=[xclean;double(xclean(ic)>1e-7)];
[x,obj,flag,info]=intlinprog([p.f;zeros(T,1)],n+(1:T),A,b,Ae,p.beq,lb,ub,x0,opts);
r=struct('case_id',p.case_id,'exitflag',flag,'lp_objective',objlp,'milp_objective',obj, ...
    'objective_minus_lp',obj-objlp,'solver_output',info);
if isempty(x)
    r.primal_violation=inf;r.integer_violation=inf;r.simultaneous_slots=inf;r.passed=false;return
end
lo=isfinite(lb);hi=isfinite(ub);
r.primal_violation=max([0;A*x-b;abs(Ae*x-p.beq);lb(lo)-x(lo);x(hi)-ub(hi)]);
r.integer_violation=max(abs(x(n+(1:T))-round(x(n+(1:T)))));
r.simultaneous_slots=sum(x(ic)>1e-7 & x(id)>1e-7);
r.passed=flag==1 && r.primal_violation<1e-6 && r.integer_violation<1e-7 && ...
    r.simultaneous_slots==0 && abs(r.objective_minus_lp)<1e-4;
end
function p=buildBoundary(name,price,L,V,eta,cap,smin,smax,s0)
T=numel(price);N=4*T+1;
p=struct('case_id',name,'f',[price(:);zeros(N-T,1)], ...
    'A',spalloc(T,N,3*T),'b',-(L(:)-V(:)), ...
    'Aeq',spalloc(T,N,4*T),'beq',zeros(T,1), ...
    'lb',[zeros(3*T,1);smin*ones(T+1,1)], ...
    'ub',[inf(T,1);cap*ones(2*T,1);smax*ones(T+1,1)],'T',T,'eta',eta);
for t=1:T
    p.A(t,t)=-1;p.A(t,T+t)=1;p.A(t,2*T+t)=-1;
    p.Aeq(t,3*T+t)=-1;p.Aeq(t,3*T+t+1)=1;
    p.Aeq(t,T+t)=-eta;p.Aeq(t,2*T+t)=1/eta;
end
p.lb(3*T+1)=s0;p.ub(3*T+1)=s0;p.lb(end)=s0;p.ub(end)=s0;
end
function writeJson(filename,value)
fid=fopen(filename,'w','n','UTF-8');assert(fid~=-1);
cleanup=onCleanup(@()fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s\n',jsonencode(value,'PrettyPrint',true));
end
